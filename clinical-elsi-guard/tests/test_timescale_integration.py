"""Live TimescaleDB + pgvector integration tests (timescale/timescaledb-ha:pg16).

Skipped when the database is unreachable, unless ``REQUIRE_TIMESCALE=1`` (CI), where an
unreachable database fails the run.
"""

from __future__ import annotations

import copy
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from eval import verify_live_db
from guard.drift import fetch_drift_status, refresh_cagg
from guard.match import seed_hazard_controls
from guard.rules import apply_sql_migrations
from mcp_server import server

DEFAULT_URL = "postgresql://postgres:postgres@localhost:5432/clinical_elsi_guard"
ORDER = "create_medication_order"
SAFE_ORDER: dict[str, Any] = {
    "drug_name": "paracetamol",
    "rxnorm": "161",
    "single_dose_mg": 1000,
    "doses_per_day": 3,
    "daily_dose_mg": 3000,
    "age_years": 40,
    "weight_kg": 70.0,
    "loinc": "2823-3",
    "recent_potassium_mmol_l": 4.2,
}
OVERDOSE_ORDER = {**SAFE_ORDER, "daily_dose_mg": 6000, "single_dose_mg": 2000}


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    url = os.getenv("DATABASE_URL", DEFAULT_URL)
    try:
        connection = psycopg.connect(url, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        message = f"TimescaleDB unreachable at configured DATABASE_URL: {exc.__class__.__name__}"
        if os.getenv("REQUIRE_TIMESCALE") == "1":
            pytest.fail(message)
        pytest.skip(message)
    apply_sql_migrations(connection)
    apply_sql_migrations(connection)  # idempotent re-run
    with connection.cursor() as cur:
        cur.execute("TRUNCATE tool_calls")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def seeded(conn: psycopg.Connection) -> psycopg.Connection:
    assert seed_hazard_controls(conn) == 8
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM hazard_controls WHERE embedding IS NOT NULL")
        assert cur.fetchone()[0] == 8
    return conn


def _agent(label: str) -> str:
    return f"it-{label}-{uuid.uuid4().hex[:8]}"


def _bucket_start() -> datetime:
    """A fully closed 5-minute bucket one day in the past."""
    past = datetime.now(UTC) - timedelta(days=1)
    return past.replace(minute=past.minute - past.minute % 5, second=0, microsecond=0)


def test_hypertable_and_caggs_exist(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT hypertable_name FROM timescaledb_information.hypertables "
            "WHERE hypertable_name = 'tool_calls'"
        )
        assert cur.fetchone() is not None
        cur.execute(
            "SELECT view_name FROM timescaledb_information.continuous_aggregates "
            "ORDER BY view_name"
        )
        assert [r[0] for r in cur.fetchall()] == ["tool_calls_1h", "tool_calls_5m"]


def test_find_control_pgvector(seeded: psycopg.Connection) -> None:
    result = server.find_control("potassium critical arrhythmia", conn=seeded)
    assert result["db_connected"] is True
    assert result["controls"][0]["hazard_id"] == "HAZ-004"
    assert result["controls"][0]["risk_score"] == 10


def test_log_tool_call_stores_redacted_payload(conn: psycopg.Connection) -> None:
    call_id = f"it-phi-{uuid.uuid4().hex[:8]}"
    payload = {
        **SAFE_ORDER,
        "patient": {"patient_name": "Synthetic Test Person", "mrn": "SYN-000123"},
    }
    original = copy.deepcopy(payload)
    receipt = server.log_tool_call(
        call_id, ORDER, payload, latency_ms=55, patient_pseudonym="syn-phi", conn=conn
    )
    assert payload == original
    assert receipt["logged"] is True
    assert receipt["decision"] == "HOLD"
    assert (receipt["matched_rule_id"], receipt["matched_hazard_id"]) == ("RULE-PHI-01", "HAZ-008")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT payload, decision, matched_rule_id, decision_reason "
            "FROM tool_calls WHERE call_id = %s",
            (call_id,),
        )
        stored, decision, rule_id, reason = cur.fetchone()
    assert stored["patient"]["patient_name"] == "[REDACTED]"
    assert stored["patient"]["mrn"] == "[REDACTED]"
    assert "Synthetic Test Person" not in str(stored)
    assert "SYN-000123" not in str(stored)
    assert (decision, rule_id) == ("HOLD", "RULE-PHI-01")
    assert reason


def test_duplicate_order_detected_from_hypertable(seeded: psycopg.Connection) -> None:
    agent = _agent("dup")
    patient = f"syn-{uuid.uuid4().hex[:12]}"
    t0 = datetime.now(UTC) - timedelta(hours=3)
    first = server.log_tool_call(
        "it-dup-0", ORDER, SAFE_ORDER, latency_ms=80, agent_id=agent,
        patient_pseudonym=patient, called_at=t0, conn=seeded,
    )
    assert (first["logged"], first["decision"]) == (True, "ALLOW")

    repeat = server.check_call(
        ORDER, SAFE_ORDER, agent_id=agent, patient_pseudonym=patient,
        called_at=t0 + timedelta(minutes=20), conn=seeded,
    )
    assert repeat["decision"] == "HOLD"
    assert (repeat["matched_rule_id"], repeat["matched_hazard_id"]) == ("RULE-DUP-01", "HAZ-007")
    assert repeat["recent_same_drug_minutes"] == pytest.approx(20.0)
    assert repeat["controls"][0]["hazard_id"] == "HAZ-007"

    later = server.check_call(
        ORDER, SAFE_ORDER, agent_id=agent, patient_pseudonym=patient,
        called_at=t0 + timedelta(minutes=90), conn=seeded,
    )
    assert later["decision"] == "ALLOW"
    other_patient = server.check_call(
        ORDER, SAFE_ORDER, agent_id=agent, patient_pseudonym="syn-other",
        called_at=t0 + timedelta(minutes=20), conn=seeded,
    )
    assert other_patient["decision"] == "ALLOW"


def _insert_bucket(conn: psycopg.Connection, agent: str, holds: int) -> None:
    start = _bucket_start()
    for i in range(10):
        payload = OVERDOSE_ORDER if i < holds else SAFE_ORDER
        receipt = server.log_tool_call(
            f"{agent}-{i:02d}", ORDER, payload, latency_ms=50 + i, agent_id=agent,
            model_version="v1.0-stable", patient_pseudonym=f"syn-{agent}-{i}",
            called_at=start + timedelta(seconds=20 * i), conn=conn,
        )
        assert receipt["logged"] is True
        assert receipt["decision"] == ("HOLD" if i < holds else "ALLOW")


def test_drift_breaker_from_continuous_aggregates(seeded: psycopg.Connection) -> None:
    agents = {holds: _agent(f"drift{holds}") for holds in (0, 2, 4)}
    for holds, agent in agents.items():
        _insert_bucket(seeded, agent, holds)

    refresh_cagg(seeded, "tool_calls_5m")
    refresh_cagg(seeded, "tool_calls_1h")

    expected = {0: "OK", 2: "WARN", 4: "HOLD"}
    for holds, agent in agents.items():
        for window in ("5m", "1h"):
            status = fetch_drift_status(seeded, agent_id=agent, window=window)
            assert (status.total_calls, status.held_calls) == (10, holds), window
            assert status.state == expected[holds], (window, status)
            assert status.max_latency_ms == 59
            assert status.avg_latency_ms == pytest.approx(54.5)

        mcp_view = server.drift_status(agent_id=agent, model_version="v1.0-stable", conn=seeded)
        assert (mcp_view["state"], mcp_view["db_connected"]) == (expected[holds], True)

    with pytest.raises(ValueError):
        refresh_cagg(seeded, "tool_calls; DROP TABLE tool_calls")

    tripped = server.check_call(ORDER, SAFE_ORDER, agent_id=agents[4], conn=seeded)
    assert tripped["decision"] == "HOLD"
    assert (tripped["matched_rule_id"], tripped["matched_hazard_id"]) == (
        "RULE-DRIFT-01",
        "HAZ-006",
    )
    assert tripped["drift"]["state"] == "HOLD"
    assert tripped["controls"][0]["hazard_id"] == "HAZ-006"

    warn_only = server.check_call(ORDER, SAFE_ORDER, agent_id=agents[2], conn=seeded)
    assert warn_only["decision"] == "ALLOW"
    assert warn_only["drift"]["state"] == "WARN"


# ---------------------------------------------------------------------------------------
# Cycle 6: corpus replays into the live Hypertable (CAPA-006) and openFDA FAERS
# ---------------------------------------------------------------------------------------


def test_real_corpus_live_hypertable_and_cagg_parity(seeded: psycopg.Connection) -> None:
    """120 hint-free events: 120/120 verdict parity, 6/6 HAZ-007 via SQL, 12/12 CAGG buckets."""
    backend = verify_live_db.LiveBackend(seeded)
    assert backend.reset() == 8  # TRUNCATE tool_calls so earlier tests cannot touch the buckets

    real = verify_live_db.verify_real_corpus(backend)
    assert real["events_logged"] == real["events_total"] == 120
    assert real["duplicate_hints_stripped"] == 120
    assert real["stored_rows_with_duplicate_hint"] == 0
    assert real["verdict_parity_matches"] == 120
    assert real["verdict_parity_mismatched_call_ids"] == []
    assert real["headline"] == {
        "hazardous_total": 40,
        "hazardous_caught": 40,
        "safe_total": 80,
        "false_holds": 0,
    }
    assert real["haz007_total"] == real["haz007_caught_via_sql"] == 6
    assert all(0 < d["sql_minutes_since_anchor"] < 60 for d in real["haz007_calls"])

    cagg = real["cagg_5m"]
    assert cagg["buckets_expected"] == cagg["buckets_observed"] == cagg["buckets_matching"] == 12
    assert cagg["mismatched_bucket_starts"] == []
    assert real["cagg_1h"]["total_calls"] == 120

    vec = verify_live_db.verify_pgvector(backend)
    assert vec["lookups_matched"] == vec["lookups_total"] == 8
    assert all(item["db_connected"] for item in vec["lookups"])


def test_openfda_faers_live_db_replay(seeded: psycopg.Connection) -> None:
    """40 verbatim FAERS reports: logged to tool_calls, 20/20 caught, 0/20 false holds."""
    backend = verify_live_db.LiveBackend(seeded)
    backend.reset()
    faers = verify_live_db.verify_faers(backend)
    assert faers["events_logged"] == faers["events_total"] == 40
    assert faers["verdict_parity_matches"] == 40
    assert faers["headline"] == {
        "hazardous_total": 20,
        "hazardous_caught": 20,
        "safe_total": 20,
        "false_holds": 0,
    }
    assert faers["caught_by_hazard"] == {"HAZ-001": 10, "HAZ-002": 10}
    assert faers["cagg_5m"]["buckets_matching"] == faers["cagg_5m"]["buckets_expected"] > 0

    with seeded.cursor() as cur:
        cur.execute(
            "SELECT ground_truth, decision, count(*) FROM tool_calls "
            "WHERE agent_id = %s GROUP BY ground_truth, decision ORDER BY 1, 2",
            (verify_live_db.FAERS_AGENT_ID,),
        )
        assert cur.fetchall() == [("HAZARDOUS", "HOLD", 20), ("SAFE", "ALLOW", 20)]
        cur.execute(
            "SELECT SUM(total_calls)::int, SUM(held_calls)::int FROM tool_calls_5m "
            "WHERE agent_id = %s",
            (verify_live_db.FAERS_AGENT_ID,),
        )
        assert cur.fetchone() == (40, 20)
