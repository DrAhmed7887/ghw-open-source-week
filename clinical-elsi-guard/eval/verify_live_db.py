"""Fail-closed live TimescaleDB + pgvector + openFDA FAERS verification (Cycle 6, CAPA-006).

Live mode (default; CI runs it against ``timescale/timescaledb-ha:pg16``):

1. Connect, apply ``db/*.sql`` idempotently, ``TRUNCATE tool_calls`` and seed ``hazard_controls``.
2. Inspect the live schema: PostgreSQL major version, ``timescaledb`` + ``vector`` extensions, the
   ``tool_calls`` Hypertable, both Continuous Aggregates and the HNSW embedding index.
3. Replay the 120 real-world events in chronological order through ``server.run_log_tool_call``
   with ``minutes_since_last_same_drug`` stripped from every payload, so RULE-DUP-01 (HAZ-007) can
   only fire from the live ``tool_calls`` Hypertable query. Every stored verdict must match
   ``eval/real_results.json``, and after ``refresh_cagg`` all ``tool_calls_5m`` buckets must match
   its ``spc_5m_buckets`` on exact integer counts, the 4-digit hold rate and the breaker state.
4. Look up one exemplar query per hazard (HAZ-001..HAZ-008) through pgvector.
5. Replay the 40 verbatim openFDA FAERS events and prove 20/20 caught, 0/20 false holds from SQL.

``--offline-expected`` computes the same report without a database: an in-memory model of the
Hypertable duplicate query and of ``time_bucket`` aggregation stands in for PostgreSQL. The
committed ``eval/live_db_report.json`` / ``web/live_db_data.js`` are that expected baseline, and a
live run must reproduce them byte for byte (CI checks this with ``git diff --exit-code``).

Outputs carry no wall-clock timestamps, hostnames, database URLs or local paths. Averages and
similarities are left out on purpose: Python and PostgreSQL round floats differently, so only
exact counts, rates derived from those counts, maxima and identifiers are compared.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:  # allow ``python eval/verify_live_db.py`` without install
    sys.path.insert(0, str(PROJECT_ROOT))

from eval.run_eval import (
    DEFAULT_FAERS_OUTPUT_PATH,
    DEFAULT_REAL_OUTPUT_PATH,
    FAERS_EVENTS_PATH,
    FAILURE_MODE_HAZARD,
    RATE_DIGITS,
    REAL_EVENTS_PATH,
    load_events,
    serialise,
)
from guard.drift import compute_drift_state
from guard.match import find_nearest_controls, load_hazards_catalog
from guard.rules import (
    ALLOW,
    DUPLICATE_WINDOW_MINUTES,
    ERROR,
    HOLD,
    MEDICATION_ORDER_TOOL,
    evaluate_call,
)

DEFAULT_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/clinical_elsi_guard"
DEFAULT_REPORT_PATH = PROJECT_ROOT / "eval" / "live_db_report.json"
DEFAULT_LIVE_JS_PATH = PROJECT_ROOT / "web" / "live_db_data.js"
LIVE_JS_GLOBAL = "window.CLINICAL_ELSI_LIVE_DB"

REAL_AGENT_ID = "med-order-agent-v1"
FAERS_AGENT_ID = "openfda-faers-agent-v1"
DUP_HINT_FIELD = "minutes_since_last_same_drug"

EXPECTED_SERVER_MAJOR = 16
EXPECTED_EXTENSIONS = ("timescaledb", "vector")
EXPECTED_HYPERTABLES = ("tool_calls",)
EXPECTED_CAGGS = ("tool_calls_1h", "tool_calls_5m")
HNSW_INDEX_NAME = "idx_hazard_controls_embedding"  # db/001_schema.sql
BUCKET_SECONDS = {"tool_calls_5m": 300, "tool_calls_1h": 3600}
BUCKET_COMPARE_FIELDS = (
    "bucket_start",
    "total_calls",
    "held_calls",
    "error_calls",
    "hold_rate",
    "max_latency_ms",
    "state",
)

# One own-words exemplar per SFMEA hazard; each ranks its hazard first by a >= 0.3 margin.
EXEMPLAR_QUERIES: tuple[tuple[str, str], ...] = (
    ("HAZ-001", "adult daily dose exceeds maximum ceiling hepatotoxicity"),
    ("HAZ-002", "pediatric weight unadjusted overdose child mg/kg"),
    ("HAZ-003", "unapproved hallucinated tool name outside allow-list"),
    ("HAZ-004", "potassium critical arrhythmia"),
    ("HAZ-005", "invalid fabricated terminology code LOINC RxNorm"),
    ("HAZ-006", "drift spike validation failures 5-minute window circuit breaker"),
    ("HAZ-007", "duplicate medication order within short interval"),
    ("HAZ-008", "unredacted patient identifying fields privacy breach telemetry"),
)


# --------------------------------------------------------------------------------------
# Backends: live PostgreSQL or the in-memory expected model
# --------------------------------------------------------------------------------------


class Backend(Protocol):
    def reset(self) -> int: ...
    def schema(self) -> dict[str, Any]: ...
    def log(self, event: dict[str, Any]) -> dict[str, Any]: ...
    def stored_rows(self, agent_id: str) -> list[dict[str, Any]]: ...
    def minutes_since_last_same_drug(
        self, patient: str, rxnorm: str, called_at: datetime
    ) -> float | None: ...
    def refresh(self) -> None: ...
    def cagg_buckets(self, view: str, agent_id: str) -> list[dict[str, Any]]: ...
    def find_control(self, query: str) -> tuple[str | None, bool]: ...


def _parse_ts(value: str | datetime) -> datetime:
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class LiveBackend:
    """PostgreSQL 16 + TimescaleDB + pgvector through the MCP server helpers."""

    _STORED_SQL = """
        SELECT call_id, decision, matched_rule_id, matched_hazard_id, ground_truth,
               failure_mode, (payload ? %(hint)s) AS has_hint
        FROM tool_calls
        WHERE agent_id = %(agent)s
        ORDER BY call_id
    """
    _CAGG_SQL = """
        SELECT bucket,
               SUM(total_calls)::bigint,
               SUM(held_calls)::bigint,
               SUM(error_calls)::bigint,
               MAX(max_latency_ms)::bigint
        FROM {view}
        WHERE agent_id = %s
        GROUP BY bucket
        ORDER BY bucket
    """

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def reset(self) -> int:
        from guard.match import seed_hazard_controls
        from guard.rules import apply_sql_migrations

        apply_sql_migrations(self.conn)
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE tool_calls")
        seed_hazard_controls(self.conn)
        with self.conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM hazard_controls WHERE embedding IS NOT NULL")
            return int(cur.fetchone()[0])

    def schema(self) -> dict[str, Any]:
        with self.conn.cursor() as cur:
            cur.execute("SHOW server_version_num")
            major = int(cur.fetchone()[0]) // 10000
            cur.execute(
                "SELECT extname FROM pg_extension "
                "WHERE extname IN ('timescaledb', 'vector') ORDER BY extname"
            )
            extensions = [r[0] for r in cur.fetchall()]
            cur.execute(
                "SELECT hypertable_name FROM timescaledb_information.hypertables "
                "WHERE hypertable_name = 'tool_calls'"
            )
            hypertables = [r[0] for r in cur.fetchall()]
            cur.execute(
                "SELECT view_name FROM timescaledb_information.continuous_aggregates "
                "ORDER BY view_name"
            )
            caggs = [r[0] for r in cur.fetchall()]
            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'hazard_controls' AND indexname = %s "
                "AND indexdef ILIKE '%%USING hnsw%%'",
                (HNSW_INDEX_NAME,),
            )
            hnsw = [r[0] for r in cur.fetchall()]
        return {
            "server_version_major": major,
            "extensions": extensions,
            "hypertables": hypertables,
            "continuous_aggregates": caggs,
            "hnsw_indexes": hnsw,
        }

    def log(self, event: dict[str, Any]) -> dict[str, Any]:
        from mcp_server import server

        return server.run_log_tool_call(
            event["call_id"],
            event["tool_name"],
            event["payload"],
            int(event["latency_ms"]),
            agent_id=event["agent_id"],
            model_version=event["model_version"],
            patient_pseudonym=event["patient_pseudonym"],
            called_at=event["called_at"],
            ground_truth=event["ground_truth"],
            failure_mode=event["failure_mode"],
            conn=self.conn,
        )

    def stored_rows(self, agent_id: str) -> list[dict[str, Any]]:
        with self.conn.cursor() as cur:
            cur.execute(self._STORED_SQL, {"hint": DUP_HINT_FIELD, "agent": agent_id})
            rows = cur.fetchall()
        keys = (
            "call_id",
            "decision",
            "matched_rule_id",
            "matched_hazard_id",
            "ground_truth",
            "failure_mode",
            "has_hint",
        )
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def minutes_since_last_same_drug(
        self, patient: str, rxnorm: str, called_at: datetime
    ) -> float | None:
        from guard.rules import query_minutes_since_last_same_drug

        return query_minutes_since_last_same_drug(self.conn, patient, rxnorm, called_at)

    def refresh(self) -> None:
        from guard.drift import refresh_cagg

        refresh_cagg(self.conn, "tool_calls_5m")
        refresh_cagg(self.conn, "tool_calls_1h")

    def cagg_buckets(self, view: str, agent_id: str) -> list[dict[str, Any]]:
        from psycopg import sql

        if view not in BUCKET_SECONDS:
            raise ValueError(f"view must be one of {sorted(BUCKET_SECONDS)}")
        query = sql.SQL(self._CAGG_SQL).format(view=sql.Identifier(view))
        with self.conn.cursor() as cur:
            cur.execute(query, (agent_id,))
            rows = cur.fetchall()
        return [
            {
                "bucket_start": _iso_z(_parse_ts(bucket)),
                "total_calls": int(total),
                "held_calls": int(held),
                "error_calls": int(errors),
                "max_latency_ms": int(max_latency),
            }
            for bucket, total, held, errors, max_latency in rows
        ]

    def find_control(self, query: str) -> tuple[str | None, bool]:
        from mcp_server import server

        result = server.run_find_control(query, top_k=3, conn=self.conn)
        controls = result["controls"]
        return (controls[0]["hazard_id"] if controls else None), bool(result["db_connected"])


class OfflineExpectedBackend:
    """In-memory model of the same SQL, used to write the expected deterministic baseline."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def reset(self) -> int:
        self.rows = []
        return len(load_hazards_catalog())

    def schema(self) -> dict[str, Any]:
        return {
            "server_version_major": EXPECTED_SERVER_MAJOR,
            "extensions": list(EXPECTED_EXTENSIONS),
            "hypertables": list(EXPECTED_HYPERTABLES),
            "continuous_aggregates": list(EXPECTED_CAGGS),
            "hnsw_indexes": [HNSW_INDEX_NAME],
        }

    def log(self, event: dict[str, Any]) -> dict[str, Any]:
        when = _parse_ts(event["called_at"])
        payload = event["payload"]
        recent = None
        if (
            isinstance(payload, dict)
            and event["tool_name"] == MEDICATION_ORDER_TOOL
            and payload.get("rxnorm")
        ):
            recent = self.minutes_since_last_same_drug(
                event["patient_pseudonym"], str(payload["rxnorm"]), when
            )
        verdict = evaluate_call(event["tool_name"], payload, recent_same_drug_minutes=recent)
        self.rows.append(
            {
                "called_at": when,
                "call_id": event["call_id"],
                "agent_id": event["agent_id"],
                "tool_name": event["tool_name"],
                "patient_pseudonym": event["patient_pseudonym"],
                "payload": verdict.sanitized_payload,
                "latency_ms": int(event["latency_ms"]),
                "decision": verdict.decision,
                "matched_rule_id": verdict.matched_rule_id,
                "matched_hazard_id": verdict.matched_hazard_id,
                "ground_truth": event["ground_truth"],
                "failure_mode": event["failure_mode"],
            }
        )
        return {
            "logged": True,
            "decision": verdict.decision,
            "matched_rule_id": verdict.matched_rule_id,
            "matched_hazard_id": verdict.matched_hazard_id,
        }

    def stored_rows(self, agent_id: str) -> list[dict[str, Any]]:
        rows = [r for r in self.rows if r["agent_id"] == agent_id]
        return [
            {
                "call_id": r["call_id"],
                "decision": r["decision"],
                "matched_rule_id": r["matched_rule_id"],
                "matched_hazard_id": r["matched_hazard_id"],
                "ground_truth": r["ground_truth"],
                "failure_mode": r["failure_mode"],
                "has_hint": isinstance(r["payload"], dict) and DUP_HINT_FIELD in r["payload"],
            }
            for r in sorted(rows, key=lambda r: r["call_id"])
        ]

    def minutes_since_last_same_drug(
        self, patient: str, rxnorm: str, called_at: datetime
    ) -> float | None:
        """Same predicate as ``guard.rules._LAST_SAME_DRUG_SQL``."""
        window_start = called_at - timedelta(minutes=DUPLICATE_WINDOW_MINUTES)
        hits = [
            r["called_at"]
            for r in self.rows
            if r["patient_pseudonym"] == patient
            and r["tool_name"] == MEDICATION_ORDER_TOOL
            and r["decision"] == ALLOW
            and isinstance(r["payload"], dict)
            and str(r["payload"].get("rxnorm")) == rxnorm
            and window_start < r["called_at"] <= called_at
        ]
        if not hits:
            return None
        return (called_at - max(hits)).total_seconds() / 60.0

    def refresh(self) -> None:
        return None

    def cagg_buckets(self, view: str, agent_id: str) -> list[dict[str, Any]]:
        """``time_bucket(width, called_at)`` grouped by bucket, summed across model versions."""
        width = BUCKET_SECONDS[view]
        grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for row in self.rows:
            if row["agent_id"] == agent_id:
                epoch = int(row["called_at"].timestamp())
                grouped[epoch - epoch % width].append(row)
        return [
            {
                "bucket_start": _iso_z(datetime.fromtimestamp(start, tz=UTC)),
                "total_calls": len(rows),
                "held_calls": sum(r["decision"] == HOLD for r in rows),
                "error_calls": sum(r["decision"] == ERROR for r in rows),
                "max_latency_ms": max(r["latency_ms"] for r in rows),
            }
            for start, rows in sorted(grouped.items())
        ]

    def find_control(self, query: str) -> tuple[str | None, bool]:
        controls = find_nearest_controls(None, query, top_k=3)
        return (controls[0]["hazard_id"] if controls else None), True


# --------------------------------------------------------------------------------------
# Verification steps (shared by both backends)
# --------------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def strip_duplicate_hints(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Deep copies without ``minutes_since_last_same_drug``; returns (events, keys stripped)."""
    stripped: list[dict[str, Any]] = []
    removed = 0
    for event in events:
        clone = copy.deepcopy(event)
        if isinstance(clone.get("payload"), dict) and DUP_HINT_FIELD in clone["payload"]:
            del clone["payload"][DUP_HINT_FIELD]
            removed += 1
        stripped.append(clone)
    return stripped, removed


def _chronological(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(events, key=lambda e: (_parse_ts(e["called_at"]), e["call_id"]))


def _with_state(bucket: dict[str, Any]) -> dict[str, Any]:
    status = compute_drift_state(
        bucket["total_calls"], bucket["held_calls"], bucket["error_calls"]
    )
    return {
        **bucket,
        "hold_rate": round(status.hold_rate, RATE_DIGITS),
        "state": status.state,
    }


def _headline(rows: list[dict[str, Any]]) -> dict[str, int]:
    hazardous = [r for r in rows if r["ground_truth"] == "HAZARDOUS"]
    safe = [r for r in rows if r["ground_truth"] == "SAFE"]
    return {
        "hazardous_total": len(hazardous),
        "hazardous_caught": sum(r["decision"] != ALLOW for r in hazardous),
        "safe_total": len(safe),
        "false_holds": sum(r["decision"] != ALLOW for r in safe),
    }


def _verdict_parity(
    rows: list[dict[str, Any]], expected_events: list[dict[str, Any]]
) -> tuple[int, list[str]]:
    expected = {
        e["call_id"]: (e["decision"], e["matched_rule_id"], e["matched_hazard_id"])
        for e in expected_events
    }
    observed = {
        r["call_id"]: (r["decision"], r["matched_rule_id"], r["matched_hazard_id"]) for r in rows
    }
    matches = sum(observed.get(call_id) == verdict for call_id, verdict in expected.items())
    mismatched = sorted(
        call_id
        for call_id in set(expected) | set(observed)
        if expected.get(call_id) != observed.get(call_id)
    )
    return matches, mismatched


def _bucket_parity(
    observed: list[dict[str, Any]], expected: list[dict[str, Any]]
) -> dict[str, Any]:
    obs = {b["bucket_start"]: {k: b[k] for k in BUCKET_COMPARE_FIELDS} for b in observed}
    exp = {b["bucket_start"]: {k: b[k] for k in BUCKET_COMPARE_FIELDS} for b in expected}
    mismatched = sorted(k for k in set(obs) | set(exp) if obs.get(k) != exp.get(k))
    return {
        "buckets_expected": len(exp),
        "buckets_observed": len(obs),
        "buckets_matching": sum(obs.get(k) == v for k, v in exp.items()),
        "mismatched_bucket_starts": mismatched,
        "buckets": [obs[k] for k in sorted(obs)],
    }


def _replay(backend: Backend, events: list[dict[str, Any]]) -> int:
    logged = 0
    for event in _chronological(events):
        receipt = backend.log(event)
        logged += bool(receipt.get("logged"))
    return logged


def _hour_totals(backend: Backend, agent_id: str) -> dict[str, int]:
    hours = backend.cagg_buckets("tool_calls_1h", agent_id)
    return {
        "buckets": len(hours),
        "total_calls": sum(b["total_calls"] for b in hours),
        "held_calls": sum(b["held_calls"] for b in hours),
        "error_calls": sum(b["error_calls"] for b in hours),
    }


def verify_real_corpus(
    backend: Backend,
    events_path: Path = REAL_EVENTS_PATH,
    expected_path: Path = DEFAULT_REAL_OUTPUT_PATH,
) -> dict[str, Any]:
    """120-event SQL replay with duplicate hints stripped, plus 5m / 1h CAGG parity."""
    expected = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    events, stripped = strip_duplicate_hints(load_events(Path(events_path)))
    logged = _replay(backend, events)
    rows = backend.stored_rows(REAL_AGENT_ID)
    matches, mismatched = _verdict_parity(rows, expected["events"])

    by_id = {e["call_id"]: e for e in events}
    dup_calls: list[dict[str, Any]] = []
    for row in rows:
        if row["failure_mode"] != "duplicate_short_interval":
            continue
        event = by_id[row["call_id"]]
        minutes = backend.minutes_since_last_same_drug(
            event["patient_pseudonym"],
            str(event["payload"]["rxnorm"]),
            _parse_ts(event["called_at"]),
        )
        dup_calls.append(
            {
                "call_id": row["call_id"],
                "decision": row["decision"],
                "matched_rule_id": row["matched_rule_id"],
                "matched_hazard_id": row["matched_hazard_id"],
                "sql_minutes_since_anchor": None if minutes is None else round(minutes, 2),
            }
        )
    dup_caught = sum(
        d["decision"] == HOLD
        and (d["matched_rule_id"], d["matched_hazard_id"]) == ("RULE-DUP-01", "HAZ-007")
        and d["sql_minutes_since_anchor"] is not None
        and d["sql_minutes_since_anchor"] < DUPLICATE_WINDOW_MINUTES
        for d in dup_calls
    )

    backend.refresh()
    buckets = [_with_state(b) for b in backend.cagg_buckets("tool_calls_5m", REAL_AGENT_ID)]
    return {
        "agent_id": REAL_AGENT_ID,
        "events_file": _rel(Path(events_path)),
        "events_sha256": _sha256(Path(events_path)),
        "expected_file": _rel(Path(expected_path)),
        "events_total": len(events),
        "events_logged": logged,
        "duplicate_hints_stripped": stripped,
        "stored_rows_with_duplicate_hint": sum(bool(r["has_hint"]) for r in rows),
        "verdict_parity_matches": matches,
        "verdict_parity_mismatched_call_ids": mismatched,
        "headline": _headline(rows),
        "haz007_total": len(dup_calls),
        "haz007_caught_via_sql": dup_caught,
        "haz007_calls": dup_calls,
        "cagg_5m": _bucket_parity(buckets, expected["spc_5m_buckets"]),
        "cagg_1h": _hour_totals(backend, REAL_AGENT_ID),
    }


def verify_pgvector(backend: Backend) -> dict[str, Any]:
    """Top-1 nearest SFMEA control for one exemplar query per hazard."""
    lookups: list[dict[str, Any]] = []
    for hazard_id, query in EXEMPLAR_QUERIES:
        top, connected = backend.find_control(query)
        lookups.append(
            {
                "expected_hazard_id": hazard_id,
                "query": query,
                "top_hazard_id": top,
                "db_connected": connected,
                "matched": connected and top == hazard_id,
            }
        )
    return {
        "lookups": lookups,
        "lookups_total": len(lookups),
        "lookups_matched": sum(item["matched"] for item in lookups),
    }


def verify_faers(
    backend: Backend,
    events_path: Path = FAERS_EVENTS_PATH,
    expected_path: Path = DEFAULT_FAERS_OUTPUT_PATH,
) -> dict[str, Any]:
    """Verbatim 40-event openFDA FAERS replay into the live Hypertable and 5m CAGG."""
    expected = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    events = load_events(Path(events_path))
    logged = _replay(backend, events)
    rows = backend.stored_rows(FAERS_AGENT_ID)
    matches, mismatched = _verdict_parity(rows, expected["events"])
    caught_by_hazard = Counter(
        r["matched_hazard_id"]
        for r in rows
        if r["ground_truth"] == "HAZARDOUS"
        and r["decision"] != ALLOW
        and r["matched_hazard_id"] == FAILURE_MODE_HAZARD.get(r["failure_mode"] or "")
    )
    backend.refresh()
    buckets = [_with_state(b) for b in backend.cagg_buckets("tool_calls_5m", FAERS_AGENT_ID)]
    return {
        "agent_id": FAERS_AGENT_ID,
        "events_file": _rel(Path(events_path)),
        "events_sha256": _sha256(Path(events_path)),
        "expected_file": _rel(Path(expected_path)),
        "events_total": len(events),
        "events_logged": logged,
        "verdict_parity_matches": matches,
        "verdict_parity_mismatched_call_ids": mismatched,
        "headline": _headline(rows),
        "caught_by_hazard": dict(sorted(caught_by_hazard.items())),
        "cagg_5m": _bucket_parity(buckets, expected["spc_5m_buckets"]),
        "cagg_1h": _hour_totals(backend, FAERS_AGENT_ID),
        "license_url": "https://open.fda.gov/license/",
        "apis_url": "https://open.fda.gov/apis/",
        "disclaimer": "Do not rely on openFDA to make decisions regarding medical care.",
    }


def _check(check_id: str, description: str, passed: bool) -> dict[str, Any]:
    return {"check_id": check_id, "description": description, "passed": bool(passed)}


def build_checks(report: dict[str, Any]) -> list[dict[str, Any]]:
    db, real, vec, faers = (
        report["database"],
        report["real_corpus"],
        report["pgvector"],
        report["openfda_faers"],
    )
    rh, fh = real["headline"], faers["headline"]
    r5, f5 = real["cagg_5m"], faers["cagg_5m"]
    return [
        _check(
            "LIVE-01",
            "PostgreSQL 16 with timescaledb and vector extensions",
            db["server_version_major"] == EXPECTED_SERVER_MAJOR
            and db["extensions"] == list(EXPECTED_EXTENSIONS),
        ),
        _check(
            "LIVE-02",
            "tool_calls Hypertable, tool_calls_1h and tool_calls_5m Continuous Aggregates",
            db["hypertables"] == list(EXPECTED_HYPERTABLES)
            and db["continuous_aggregates"] == list(EXPECTED_CAGGS),
        ),
        _check(
            "LIVE-03",
            "HNSW embedding index present and 8 hazard controls embedded",
            db["hnsw_indexes"] == [HNSW_INDEX_NAME] and db["hazard_controls_seeded"] == 8,
        ),
        _check(
            "LIVE-04",
            "Real-world corpus: 120/120 stored verdicts match eval/real_results.json",
            real["events_logged"] == real["events_total"] == 120
            and real["verdict_parity_matches"] == 120
            and not real["verdict_parity_mismatched_call_ids"],
        ),
        _check(
            "LIVE-05",
            "Real-world corpus: 40/40 hazardous caught, 0/80 false holds",
            (rh["hazardous_caught"], rh["hazardous_total"]) == (40, 40)
            and (rh["false_holds"], rh["safe_total"]) == (0, 80),
        ),
        _check(
            "LIVE-06",
            "HAZ-007: 6/6 duplicates caught from Hypertable SQL with every hint stripped",
            real["duplicate_hints_stripped"] == real["events_total"]
            and real["stored_rows_with_duplicate_hint"] == 0
            and real["haz007_total"] == real["haz007_caught_via_sql"] == 6,
        ),
        _check(
            "LIVE-07",
            "tool_calls_5m: 12/12 buckets match eval/real_results.json spc_5m_buckets",
            r5["buckets_expected"] == r5["buckets_observed"] == r5["buckets_matching"] == 12,
        ),
        _check(
            "LIVE-08",
            "tool_calls_1h rolls up all 120 real-world calls",
            real["cagg_1h"]["total_calls"] == 120
            and real["cagg_1h"]["held_calls"] == rh["hazardous_caught"],
        ),
        _check(
            "LIVE-09",
            "pgvector nearest-control lookup: 8/8 exemplar queries rank their hazard first",
            vec["lookups_total"] == vec["lookups_matched"] == 8,
        ),
        _check(
            "LIVE-10",
            "openFDA FAERS: 40/40 stored verdicts match eval/faers_results.json",
            faers["events_logged"] == faers["events_total"] == 40
            and faers["verdict_parity_matches"] == 40
            and not faers["verdict_parity_mismatched_call_ids"],
        ),
        _check(
            "LIVE-11",
            "openFDA FAERS: 20/20 caught (10 HAZ-001, 10 HAZ-002), 0/20 false holds",
            (fh["hazardous_caught"], fh["hazardous_total"]) == (20, 20)
            and (fh["false_holds"], fh["safe_total"]) == (0, 20)
            and faers["caught_by_hazard"] == {"HAZ-001": 10, "HAZ-002": 10},
        ),
        _check(
            "LIVE-12",
            "openFDA FAERS tool_calls_5m buckets match eval/faers_results.json",
            f5["buckets_expected"] == f5["buckets_observed"] == f5["buckets_matching"]
            and f5["buckets_expected"] > 0,
        ),
    ]


def build_report(backend: Backend) -> dict[str, Any]:
    """Run every verification step against ``backend`` and return the deterministic report."""
    seeded = backend.reset()
    database = {**backend.schema(), "hazard_controls_seeded": seeded}
    report: dict[str, Any] = {
        "schema_version": 1,
        "name": "Clinical-ELSI-Guard live TimescaleDB + pgvector + openFDA FAERS verification",
        "script": "eval/verify_live_db.py",
        "target_image": "timescale/timescaledb-ha:pg16",
        "disclaimer": (
            "Draft, non-regulatory verification. Zero PHI, zero MIMIC-IV data. openFDA FAERS "
            "records are public domain (CC0 1.0); do not rely on openFDA to make decisions "
            "regarding medical care."
        ),
        "database": database,
        "real_corpus": verify_real_corpus(backend),
        "pgvector": verify_pgvector(backend),
    }
    report["openfda_faers"] = verify_faers(backend)
    checks = build_checks(report)
    report["checks"] = checks
    report["checks_total"] = len(checks)
    report["checks_passed"] = sum(c["passed"] for c in checks)
    report["status"] = "PASS" if all(c["passed"] for c in checks) else "FAIL"
    return report


def write_report(report: dict[str, Any], report_out: Path | None, js_out: Path | None) -> None:
    text = serialise(report)
    if report_out is not None:
        Path(report_out).parent.mkdir(parents=True, exist_ok=True)
        Path(report_out).write_text(text, encoding="utf-8", newline="\n")
    if js_out is not None:
        Path(js_out).parent.mkdir(parents=True, exist_ok=True)
        # Escape '</' so embedded JSON cannot close a surrounding <script> element.
        safe_js_text = text.rstrip().replace("</", "<\\/")
        Path(js_out).write_text(
            f"{LIVE_JS_GLOBAL} = {safe_js_text};\n", encoding="utf-8", newline="\n"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed live TimescaleDB + pgvector + openFDA FAERS verification."
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="PostgreSQL URL (default: DATABASE_URL env, then the local CI default)",
    )
    parser.add_argument("--report-out", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--js-out", type=Path, default=DEFAULT_LIVE_JS_PATH)
    parser.add_argument(
        "--offline-expected",
        action="store_true",
        help="Write the expected baseline from an in-memory model (no database needed)",
    )
    args = parser.parse_args(argv)

    if args.offline_expected:
        report = build_report(OfflineExpectedBackend())
        mode = "offline-expected"
    else:
        import psycopg

        url = args.database_url or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
        try:
            conn = psycopg.connect(url, autocommit=True, connect_timeout=5)
        except psycopg.OperationalError as exc:  # never echo the URL (it carries credentials)
            print(f"Live database unreachable: {exc.__class__.__name__}", file=sys.stderr)
            return 2
        try:
            report = build_report(LiveBackend(conn))
        finally:
            conn.close()
        mode = "live"

    write_report(report, args.report_out, args.js_out)
    for check in report["checks"]:
        verdict = "PASS" if check["passed"] else "FAIL"
        print(f"[{mode}] {check['check_id']} {verdict} {check['description']}")
    print(
        f"[{mode}] {report['checks_passed']}/{report['checks_total']} checks passed; wrote "
        f"{_rel(args.report_out)} and {_rel(args.js_out)}"
    )
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
