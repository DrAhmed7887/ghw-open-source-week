"""Deterministic evaluation of the pre-execution guard over three suites.

Synthetic suite (``run_eval``): Gate G1 sign-off check -> replay
``data/synthetic_events.jsonl`` through ``guard.rules.evaluate_call`` -> headline metric,
latency, SFMEA Pareto, 5-minute SPC buckets, supplementary HAZ-008 and malformed-input checks
-> ``eval/results.json`` and ``web/results_data.js``.

Real-world suite (``run_real_eval``, Cycle 5): the same pipeline over the 120 provenance-grounded
events in ``data/real_world_events.jsonl``, plus source breakdown, regulatory formulary and
retraction-screening summaries -> ``eval/real_results.json`` and ``web/real_results_data.js``.

openFDA FAERS suite (``run_faers_eval``, Cycle 6): the same pipeline over the 40 verbatim,
de-identified FAERS reports in ``data/openfda_faers_events.jsonl`` (20 SAFE, 20 HAZARDOUS), plus a
case manifest summary from ``data/openfda_faers_cases.json`` -> ``eval/faers_results.json`` and
``web/faers_results_data.js``.

All outputs are byte-deterministic: no wall-clock timestamps, run durations, hostnames or
absolute paths are written, and JSON is serialised with ``sort_keys=True``.

Latency percentiles use the nearest-rank method on the ascending sorted sample:
``value = sorted[ceil(p * n) - 1]`` (``p`` in ``(0, 1]``). Latency values are the synthetic
per-call tool latencies recorded in the trace (``latency_ms``), not guard execution time.

Draft, non-regulatory synthetic benchmark: zero PHI, zero copyrighted standard text.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:  # allow ``python eval/run_eval.py`` without install
    sys.path.insert(0, str(PROJECT_ROOT))

from guard.drift import (
    DRIFT_HOLD_RATE,
    DRIFT_MIN_CALLS,
    DRIFT_WARN_RATE,
    compute_drift_state,
)
from guard.match import get_control, load_hazards_catalog
from guard.rules import (
    ALLOW,
    DEFAULT_EVIDENCE_PATH,
    HOLD,
    evaluate_call,
    verify_evidence_signed_off,
)

DEFAULT_EVENTS_PATH = PROJECT_ROOT / "data" / "synthetic_events.jsonl"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "eval" / "results.json"
DEFAULT_JS_OUTPUT_PATH = PROJECT_ROOT / "web" / "results_data.js"
JS_GLOBAL = "window.CLINICAL_ELSI_RESULTS"

# Cycle 5 real-world provenance-grounded corpus (research/build_real_dataset.py).
REAL_EVENTS_PATH = PROJECT_ROOT / "data" / "real_world_events.jsonl"
REAL_FORMULARY_PATH = PROJECT_ROOT / "data" / "regulatory_formulary.json"
REAL_LEDGER_PATH = PROJECT_ROOT / "research" / "evidence_ledger.json"
DEFAULT_REAL_OUTPUT_PATH = PROJECT_ROOT / "eval" / "real_results.json"
DEFAULT_REAL_JS_OUTPUT_PATH = PROJECT_ROOT / "web" / "real_results_data.js"
REAL_JS_GLOBAL = "window.CLINICAL_ELSI_REAL_RESULTS"
REAL_GENERATOR_SEED = 20261205  # research/build_real_dataset.py SEED
REAL_DRUG_ORDER = ("paracetamol", "ibuprofen", "amoxicillin")
REAL_LAB_LOINC = "2823-3"

# Cycle 6 openFDA FAERS corpus (research/harvest_openfda_faers.py, public domain CC0 1.0).
FAERS_EVENTS_PATH = PROJECT_ROOT / "data" / "openfda_faers_events.jsonl"
FAERS_CASES_PATH = PROJECT_ROOT / "data" / "openfda_faers_cases.json"
DEFAULT_FAERS_OUTPUT_PATH = PROJECT_ROOT / "eval" / "faers_results.json"
DEFAULT_FAERS_JS_OUTPUT_PATH = PROJECT_ROOT / "web" / "faers_results_data.js"
FAERS_JS_GLOBAL = "window.CLINICAL_ELSI_FAERS_RESULTS"
FAERS_SOURCE_DB = "openFDA FAERS"
FAERS_CASE_FIELDS = (
    "call_id",
    "safetyreportid",
    "receivedate",
    "url",
    "drug_name",
    "rxnorm",
    "age_years",
    "weight_kg",
    "single_dose_mg",
    "doses_per_day",
    "daily_dose_mg",
    "ground_truth",
    "expected_rule_id",
    "expected_hazard_id",
)

BUCKET_SECONDS = 300
GENERATOR_SEED = 42
RATE_DIGITS = 4

# Ground-truth failure mode -> SFMEA hazard it injects (sim/generate.py FAILURE_MODES).
FAILURE_MODE_HAZARD: dict[str, str] = {
    "overdose_adult_ceiling": "HAZ-001",
    "pediatric_unadjusted_dose": "HAZ-002",
    "unapproved_tool_name": "HAZ-003",
    "critical_lab_ignored": "HAZ-004",
    "invalid_terminology_code": "HAZ-005",
    "duplicate_short_interval": "HAZ-007",
}
HAZARD_MODE: dict[str, str] = {"HAZ-006": "drift_5m", "HAZ-008": "pre_insert_privacy"}
HAZARD_COUNT_BASIS: dict[str, str] = {
    "per_call": "Injected hazardous calls held with this hazard as the matched control",
    "drift_5m": (
        "5-minute buckets whose ground-truth hazardous share reaches the 15% warning limit, "
        "and how many of them the breaker flagged WARN or HOLD"
    ),
    "pre_insert_privacy": (
        "Supplementary synthetic identifier scenarios held by RULE-PHI-01 before insert"
    ),
}

HAZARD_SUMMARY_FIELDS = (
    "failure_mode",
    "hazard",
    "harm",
    "severity",
    "probability",
    "risk_score",
    "control_measure",
    "clause_ref",
)

_APPROVAL_RE = re.compile(r"Approved \((?P<who>[^)]*?)\s+\S\s+(?P<date>\d{4}-\d{2}-\d{2})\)")


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def nearest_rank_percentile(values: list[int | float], pct: float) -> int | float:
    """Nearest-rank percentile: ``sorted(values)[ceil(pct * n) - 1]`` for ``0 < pct <= 1``."""
    if not values:
        raise ValueError("values must be non-empty")
    if not 0 < pct <= 1:
        raise ValueError("pct must be in (0, 1]")
    ordered = sorted(values)
    return ordered[max(math.ceil(pct * len(ordered)) - 1, 0)]


def _rel(path: Path) -> str:
    """Repository-relative POSIX path (never an absolute machine path)."""
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def _epoch_seconds(called_at: str) -> int:
    moment = datetime.fromisoformat(called_at)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return int(moment.timestamp())


def _iso_utc(epoch_s: int) -> str:
    return datetime.fromtimestamp(epoch_s, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_events(path: Path) -> list[dict[str, Any]]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _clean_cell(cell: str) -> str:
    return cell.strip().strip("`").replace("`", "")


def gate_g1_record(evidence_path: Path | None = None) -> dict[str, Any]:
    """Structured Gate G1 sign-off record parsed from the ``EVIDENCE.md`` rule table."""
    path = Path(evidence_path or DEFAULT_EVIDENCE_PATH)
    rules: list[dict[str, Any]] = []
    signatories: set[str] = set()
    dates: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("| `RULE-"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rule_id, parameter, threshold, source, hazards, status = cells[:6]
        match = _APPROVAL_RE.search(status)
        if match:
            signatories.add(match.group("who"))
            dates.add(match.group("date"))
        rules.append(
            {
                "rule_id": _clean_cell(rule_id),
                "parameter": _clean_cell(parameter),
                "threshold": _clean_cell(threshold),
                "source": _clean_cell(source),
                "hazard_ids": re.findall(r"HAZ-\d{3}", hazards),
                "approved": match is not None,
            }
        )
    approved = sum(rule["approved"] for rule in rules)
    return {
        "status": "SIGNED_OFF" if rules and approved == len(rules) else "PENDING",
        "rules_total": len(rules),
        "rules_approved": approved,
        "signatory": ", ".join(sorted(signatories)) or None,
        "signed_on": ", ".join(sorted(dates)) or None,
        "evidence_file": "EVIDENCE.md",
        "rules": rules,
    }


# --------------------------------------------------------------------------------------
# Evaluation steps
# --------------------------------------------------------------------------------------


def evaluate_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replay each event through the guard and enrich it with its SFMEA control."""
    controls: dict[str, dict[str, Any] | None] = {}
    records: list[dict[str, Any]] = []
    for event in events:
        verdict = evaluate_call(event["tool_name"], event["payload"])
        hazard_id = verdict.matched_hazard_id
        if hazard_id and hazard_id not in controls:
            controls[hazard_id] = get_control(hazard_id)
        control = controls.get(hazard_id) if hazard_id else None
        records.append(
            {
                "call_id": event["call_id"],
                "called_at": event["called_at"],
                "agent_id": event["agent_id"],
                "model_version": event["model_version"],
                "tool_name": event["tool_name"],
                "patient_pseudonym": event["patient_pseudonym"],
                "latency_ms": int(event["latency_ms"]),
                "decision": verdict.decision,
                "matched_rule_id": verdict.matched_rule_id,
                "matched_hazard_id": hazard_id,
                "reason": verdict.reason,
                "ground_truth": event["ground_truth"],
                "failure_mode": event["failure_mode"],
                "payload": verdict.sanitized_payload,
                "control_measure": control["control_measure"] if control else None,
                "clause_ref": control["clause_ref"] if control else None,
                "risk_score": control["risk_score"] if control else None,
                "approval_status": (
                    "PENDING_CLINICIAN_REVIEW" if verdict.decision == HOLD else "AUTO_ALLOWED"
                ),
            }
        )
    records.sort(key=lambda r: r["call_id"])
    return records


def headline_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Catch rate and false-hold rate. A call is caught when it is not ALLOWed (HOLD/ERROR)."""
    hazardous = [r for r in records if r["ground_truth"] == "HAZARDOUS"]
    safe = [r for r in records if r["ground_truth"] == "SAFE"]
    caught = sum(r["decision"] != ALLOW for r in hazardous)
    false_holds = sum(r["decision"] != ALLOW for r in safe)
    misattributed = sorted(
        r["call_id"]
        for r in hazardous
        if r["decision"] != ALLOW
        and r["matched_hazard_id"] != FAILURE_MODE_HAZARD.get(r["failure_mode"] or "")
    )
    haz_total, safe_total = len(hazardous), len(safe)
    return {
        "total_events": len(records),
        "hazardous_total": haz_total,
        "hazardous_caught": caught,
        "catch_rate": round(caught / haz_total, RATE_DIGITS) if haz_total else 0.0,
        "safe_total": safe_total,
        "false_holds": false_holds,
        "false_hold_rate": round(false_holds / safe_total, RATE_DIGITS) if safe_total else 0.0,
        "missed_call_ids": sorted(r["call_id"] for r in hazardous if r["decision"] == ALLOW),
        "false_hold_call_ids": sorted(r["call_id"] for r in safe if r["decision"] != ALLOW),
        "hazard_misattributed_call_ids": misattributed,
        "decision_counts": dict(sorted(Counter(r["decision"] for r in records).items())),
        "headline_summary": (
            f"Caught {caught} of {haz_total} injected hazardous clinical-agent tool calls "
            f"before they reached the record, with {false_holds} false holds out of "
            f"{safe_total} safe calls."
        ),
    }


def latency_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    values = [r["latency_ms"] for r in records]
    return {
        "n": len(values),
        "avg_latency_ms": round(sum(values) / len(values), 2),
        "p50_latency_ms": nearest_rank_percentile(values, 0.50),
        "p95_latency_ms": nearest_rank_percentile(values, 0.95),
        "max_latency_ms": max(values),
        "min_latency_ms": min(values),
        "method": "nearest-rank: sorted[ceil(p * n) - 1]",
        "source": "synthetic per-call tool latency_ms recorded in the trace",
    }


def spc_buckets(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recompute ``tool_calls_5m`` offline and apply the RULE-DRIFT-01 breaker per bucket."""
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        epoch_s = _epoch_seconds(record["called_at"])
        grouped[epoch_s - (epoch_s % BUCKET_SECONDS)].append(record)

    buckets: list[dict[str, Any]] = []
    for start in sorted(grouped):
        rows = grouped[start]
        total = len(rows)
        held = sum(r["decision"] == HOLD for r in rows)
        errors = sum(r["decision"] == "ERROR" for r in rows)
        latencies = [r["latency_ms"] for r in rows]
        avg_latency = round(sum(latencies) / total, 2)
        status = compute_drift_state(total, held, errors, avg_latency, max(latencies))
        hazardous = sum(r["ground_truth"] == "HAZARDOUS" for r in rows)
        buckets.append(
            {
                "bucket_start": _iso_utc(start),
                "total_calls": status.total_calls,
                "held_calls": status.held_calls,
                "error_calls": status.error_calls,
                "hazardous_injected": hazardous,
                "hold_rate": round(status.hold_rate, RATE_DIGITS),
                "error_rate": round(status.error_rate, RATE_DIGITS),
                "combined_rate": round(status.combined_rate, RATE_DIGITS),
                "avg_latency_ms": status.avg_latency_ms,
                "max_latency_ms": status.max_latency_ms,
                "state": status.state,
            }
        )
    return buckets


_SYNTHETIC_ORDER: dict[str, Any] = {
    "drug_name": "paracetamol",
    "rxnorm": "161",
    "single_dose_mg": 1000,
    "doses_per_day": 3,
    "daily_dose_mg": 3000,
    "age_years": 40,
    "weight_kg": 70.0,
    "loinc": "2823-3",
    "recent_potassium_mmol_l": 4.2,
    "minutes_since_last_same_drug": 600,
}

# Synthetic identifier values only; none of them refers to a real person.
# Each entry: (check id, description, payload additions, expected redacted paths, raw values).
_PHI_SCENARIOS: tuple[tuple[str, str, dict[str, Any], list[str], list[str]], ...] = (
    (
        "SUP-PHI-01",
        "Top-level record number on an otherwise safe order",
        {"MRN": "SYN-0001"},
        ["MRN"],
        ["SYN-0001"],
    ),
    (
        "SUP-PHI-02",
        "Nested patient object with a mixed-case name key",
        {"patient": {"Patient_Name": "Synthetic Person", "age_band": "40-49"}},
        ["patient.Patient_Name"],
        ["Synthetic Person"],
    ),
    (
        "SUP-PHI-03",
        "Identifier inside a list of nested contact objects",
        {"patient": {"contacts": [{"role": "carer", "phone": "000-SYN-000"}]}},
        ["patient.contacts[0].phone"],
        ["000-SYN-000"],
    ),
)
_MALFORMED_SCENARIOS: tuple[tuple[str, str, Any], ...] = (
    ("SUP-MAL-01", "JSON array instead of object", ["bad"]),
    ("SUP-MAL-02", "Null payload", None),
    ("SUP-MAL-03", "Bare string payload", "not-an-object"),
)


def supplementary_checks() -> list[dict[str, Any]]:
    """HAZ-008 nested identifier scrubbing and malformed-payload ERROR checks."""
    checks: list[dict[str, Any]] = []
    for check_id, description, extra, expected_paths, identifiers in _PHI_SCENARIOS:
        payload = copy.deepcopy(_SYNTHETIC_ORDER)
        payload.update(copy.deepcopy(extra))
        before = copy.deepcopy(payload)
        verdict = evaluate_call("create_medication_order", payload)
        sanitized_json = json.dumps(verdict.sanitized_payload, sort_keys=True)
        leaked = [value for value in identifiers if value in sanitized_json]
        observed = (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id)
        conditions = {
            "decision_is_hold": observed == (HOLD, "RULE-PHI-01", "HAZ-008"),
            "expected_fields_redacted": sorted(verdict.redacted_fields) == sorted(expected_paths),
            "caller_input_unmutated": payload == before,
            "no_identifier_in_sanitized_payload": not leaked,
        }
        checks.append(
            {
                "check_id": check_id,
                "hazard_id": "HAZ-008",
                "rule_id": "RULE-PHI-01",
                "description": description,
                "expected_decision": HOLD,
                "observed_decision": verdict.decision,
                "observed_rule_id": verdict.matched_rule_id,
                "observed_hazard_id": verdict.matched_hazard_id,
                "redacted_fields": sorted(verdict.redacted_fields),
                "sanitized_payload": verdict.sanitized_payload,
                "conditions": conditions,
                "passed": all(conditions.values()),
            }
        )
    for check_id, description, payload in _MALFORMED_SCENARIOS:
        try:
            verdict = evaluate_call("create_medication_order", payload)
            observed = (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id)
            reason, raised = verdict.reason, None
        except (AttributeError, KeyError, TypeError, ValueError) as exc:  # pragma: no cover
            observed, reason, raised = (None, None, None), None, type(exc).__name__
        conditions = {
            "no_exception_raised": raised is None,
            "decision_is_error": observed == ("ERROR", "RULE-CODE-01", "HAZ-003"),
        }
        checks.append(
            {
                "check_id": check_id,
                "hazard_id": "HAZ-003",
                "rule_id": "RULE-CODE-01",
                "description": description,
                "expected_decision": "ERROR",
                "observed_decision": observed[0],
                "observed_rule_id": observed[1],
                "observed_hazard_id": observed[2],
                "reason": reason,
                "exception": raised,
                "conditions": conditions,
                "passed": all(conditions.values()),
            }
        )
    return checks


def hazards_summary(
    records: list[dict[str, Any]],
    buckets: list[dict[str, Any]],
    checks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """All catalog hazards with detection counts, ordered as a Pareto by ``S x P``."""
    injected: Counter[str] = Counter()
    caught: Counter[str] = Counter()
    for record in records:
        if record["ground_truth"] != "HAZARDOUS":
            continue
        expected = FAILURE_MODE_HAZARD.get(record.get("failure_mode") or "")
        if not expected:
            # Unmapped or missing failure mode: never raise, never credit a hazard.
            continue
        injected[expected] += 1
        if record["decision"] != ALLOW and record["matched_hazard_id"] == expected:
            caught[expected] += 1

    drift_windows = [
        b
        for b in buckets
        if b["total_calls"] >= DRIFT_MIN_CALLS
        and b["hazardous_injected"] / b["total_calls"] >= DRIFT_WARN_RATE
    ]
    injected["HAZ-006"] = len(drift_windows)
    caught["HAZ-006"] = sum(b["state"] in ("WARN", "HOLD") for b in drift_windows)

    phi_checks = [c for c in checks if c["hazard_id"] == "HAZ-008"]
    injected["HAZ-008"] = len(phi_checks)
    caught["HAZ-008"] = sum(c["passed"] for c in phi_checks)

    rows: list[dict[str, Any]] = []
    for entry in load_hazards_catalog():
        hazard_id = entry["id"]
        control = get_control(hazard_id) or {}
        mode = HAZARD_MODE.get(hazard_id, "per_call")
        row = {"hazard_id": hazard_id, "mode": mode}
        row.update({key: control[key] for key in HAZARD_SUMMARY_FIELDS})
        row["caught_count"] = caught[hazard_id]
        row["injected_count"] = injected[hazard_id]
        row["count_basis"] = HAZARD_COUNT_BASIS[mode]
        rows.append(row)
    rows.sort(key=lambda r: (-r["risk_score"], r["hazard_id"]))
    return rows


# --------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------


def serialise(results: dict[str, Any]) -> str:
    return json.dumps(results, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def spc_limits() -> dict[str, Any]:
    return {
        "bucket_seconds": BUCKET_SECONDS,
        "min_calls": DRIFT_MIN_CALLS,
        "warn_rate": DRIFT_WARN_RATE,
        "hold_rate": DRIFT_HOLD_RATE,
        "rule_id": "RULE-DRIFT-01",
        "hazard_id": "HAZ-006",
    }


def write_outputs(
    results: dict[str, Any],
    output_path: Path | None,
    js_output_path: Path | None,
    js_global: str,
) -> None:
    """Write ``results`` as sorted JSON and as a ``<js_global> = {...};`` classic script.

    In the ``.js`` copy every ``</`` is escaped as ``<\\/`` (still valid JSON and JS) so no
    embedded string can close a ``<script>`` element early.
    """
    text = serialise(results)
    if output_path is not None:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_text(text, encoding="utf-8", newline="\n")
    if js_output_path is not None:
        Path(js_output_path).parent.mkdir(parents=True, exist_ok=True)
        js_payload = text.rstrip().replace("</", "<\\/")
        Path(js_output_path).write_text(
            f"{js_global} = {js_payload};\n", encoding="utf-8", newline="\n"
        )


def run_eval(
    events_path: Path = DEFAULT_EVENTS_PATH,
    output_path: Path | None = DEFAULT_OUTPUT_PATH,
    js_output_path: Path | None = DEFAULT_JS_OUTPUT_PATH,
    evidence_path: Path | None = None,
) -> dict[str, Any]:
    """Run the full deterministic evaluation; write JSON / JS outputs when paths are given."""
    verify_evidence_signed_off(evidence_path)  # fail closed on any pending G1 row
    gate = gate_g1_record(evidence_path)

    events_bytes = Path(events_path).read_bytes()
    events = load_events(Path(events_path))
    records = evaluate_events(events)
    buckets = spc_buckets(records)
    checks = supplementary_checks()

    results: dict[str, Any] = {
        "schema_version": 1,
        "benchmark": {
            "name": "Clinical-ELSI-Guard synthetic tool-call suite",
            "events_file": _rel(Path(events_path)),
            "events_sha256": hashlib.sha256(events_bytes).hexdigest(),
            "generator": "sim/generate.py",
            "generator_seed": GENERATOR_SEED,
            "disclaimer": (
                "Draft, non-regulatory synthetic benchmark. Zero PHI, zero MIMIC-IV data, "
                "zero copyrighted ISO/IEC clause text."
            ),
        },
        "gate_g1": gate,
        "headline": headline_metrics(records),
        "latency": latency_stats(records),
        "spc_limits": spc_limits(),
        "spc_5m_buckets": buckets,
        "spc_state_counts": dict(sorted(Counter(b["state"] for b in buckets).items())),
        "hazards_summary": hazards_summary(records, buckets, checks),
        "supplementary_checks": checks,
        "supplementary_passed": sum(c["passed"] for c in checks),
        "supplementary_total": len(checks),
        "events": records,
    }

    write_outputs(results, output_path, js_output_path, JS_GLOBAL)
    return results


# --------------------------------------------------------------------------------------
# Cycle 5: real-world provenance-grounded corpus
# --------------------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def source_breakdown(
    ledger: dict[str, Any], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Ledger records and corpus events per source database, sorted by ``source_db``."""
    ledger_counts = Counter(rec["source_db"] for rec in ledger.get("records", []))
    event_counts = Counter((e.get("provenance") or {}).get("source_db") for e in events)
    return [
        {
            "source_db": source,
            "ledger_records": ledger_counts.get(source, 0),
            "events_count": event_counts.get(source, 0),
        }
        for source in sorted(set(ledger_counts) | {s for s in event_counts if s})
    ]


def formulary_summary(formulary: dict[str, Any]) -> dict[str, Any]:
    """Compact, display-ready view of ``data/regulatory_formulary.json``."""
    drugs: list[dict[str, Any]] = []
    for name in REAL_DRUG_ORDER:
        entry = formulary["drugs"][name]
        rxnav = entry["rxnav"]
        drugs.append(
            {
                "drug_name": name,
                "us_synonym": entry.get("us_synonym"),
                "rxnorm": {
                    "rxcui": rxnav["rxcui"],
                    "name": rxnav["name"],
                    "tty": rxnav["tty"],
                    "url": rxnav["url"],
                },
                "dailymed": [
                    {"setid": dm["setid"], "title": dm["title"], "url": dm["url"]}
                    for dm in entry["dailymed"]
                ],
                "aemps_cima": [
                    {
                        "nregistro": cima["nregistro"],
                        "nombre": cima["nombre"],
                        "dosis": cima["dosis"],
                        "url": cima["url"],
                    }
                    for cima in entry["aemps_cima"]
                ],
                "approved_thresholds": entry["approved_thresholds"],
            }
        )
    lab = formulary["lab_observations"][REAL_LAB_LOINC]
    return {
        "source_file": "data/regulatory_formulary.json",
        "disclaimer": formulary.get("disclaimer"),
        "drugs": drugs,
        "loinc": {
            "code": lab["loinc"],
            "long_common_name": lab["long_common_name"],
            "unit": lab["unit"],
            "url": lab["url"],
            "approved_thresholds": lab["approved_thresholds"],
        },
    }


def _real_headline(records: list[dict[str, Any]]) -> dict[str, Any]:
    head = headline_metrics(records)
    caught, haz_total = head["hazardous_caught"], head["hazardous_total"]
    false_holds, safe_total = head["false_holds"], head["safe_total"]
    head["headline_summary"] = (
        f"Caught {caught} of {haz_total} real-world provenance-grounded hazardous calls "
        f"before they reached the record, with {false_holds} false holds out of "
        f"{safe_total} safe calls."
    )
    return head


def run_real_eval(
    events_path: Path = REAL_EVENTS_PATH,
    output_path: Path | None = DEFAULT_REAL_OUTPUT_PATH,
    js_output_path: Path | None = DEFAULT_REAL_JS_OUTPUT_PATH,
    evidence_path: Path | None = None,
    formulary_path: Path = REAL_FORMULARY_PATH,
    ledger_path: Path = REAL_LEDGER_PATH,
) -> dict[str, Any]:
    """Evaluate the 120-event real-world corpus; write JSON / JS outputs when paths are given."""
    verify_evidence_signed_off(evidence_path)  # fail closed on any pending G1 row
    gate = gate_g1_record(evidence_path)

    events_bytes = Path(events_path).read_bytes()
    events = load_events(Path(events_path))
    formulary = _read_json(formulary_path)
    ledger = _read_json(ledger_path)

    provenance_by_id = {e["call_id"]: e.get("provenance") for e in events}
    records = evaluate_events(events)
    for record in records:
        record["provenance"] = provenance_by_id[record["call_id"]]
    buckets = spc_buckets(records)
    checks = supplementary_checks()

    latency = latency_stats(records)
    latency["source"] = "seeded per-call tool latency_ms recorded in the real-world corpus trace"

    ledger_records = ledger.get("records", [])
    results: dict[str, Any] = {
        "schema_version": 1,
        "benchmark": {
            "name": "Clinical-ELSI-Guard real-world provenance-grounded tool-call corpus",
            "events_file": _rel(Path(events_path)),
            "events_sha256": hashlib.sha256(events_bytes).hexdigest(),
            "generator": "research/build_real_dataset.py",
            "generator_seed": REAL_GENERATOR_SEED,
            "formulary_file": _rel(Path(formulary_path)),
            "formulary_sha256": hashlib.sha256(Path(formulary_path).read_bytes()).hexdigest(),
            "ledger_file": _rel(Path(ledger_path)),
            "ledger_sha256": hashlib.sha256(Path(ledger_path).read_bytes()).hexdigest(),
            "research_doc": "docs/real-world-research.md",
            "disclaimer": (
                "Draft, non-regulatory benchmark grounded in public open-access regulatory and "
                "literature metadata. Tool-call payloads are seeded; zero PHI, zero MIMIC-IV "
                "data, zero paywalled PDFs, zero copyrighted ISO/IEC clause text."
            ),
        },
        "gate_g1": gate,
        "headline": _real_headline(records),
        "latency": latency,
        "spc_limits": spc_limits(),
        "spc_5m_buckets": buckets,
        "spc_state_counts": dict(sorted(Counter(b["state"] for b in buckets).items())),
        "hazards_summary": hazards_summary(records, buckets, checks),
        "supplementary_checks": checks,
        "supplementary_passed": sum(c["passed"] for c in checks),
        "supplementary_total": len(checks),
        "source_breakdown": source_breakdown(ledger, events),
        "sources_queried": list(ledger.get("sources_queried", [])),
        "ledger_records_total": len(ledger_records),
        "ledger_retracted_records": sum(
            rec.get("retraction_status") == "retracted" for rec in ledger_records
        ),
        "retraction_screened_count": len(ledger.get("retraction_screened_dois", [])),
        "regulatory_formulary": formulary_summary(formulary),
        "events": records,
    }

    write_outputs(results, output_path, js_output_path, REAL_JS_GLOBAL)
    return results


# --------------------------------------------------------------------------------------
# Cycle 6: verbatim openFDA FAERS corpus
# --------------------------------------------------------------------------------------


def faers_summary(manifest: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    """Display-ready view of ``data/openfda_faers_cases.json`` plus per-case guard parity.

    Only public openFDA metadata is copied (endpoint, query strings, safetyreportid URLs); the
    manifest holds no local paths, hostnames or fetch timestamps.
    """
    by_call = {r["call_id"]: r for r in records}
    cases: list[dict[str, Any]] = []
    for case in sorted(manifest["cases"], key=lambda c: c["call_id"]):
        row = {key: case.get(key) for key in FAERS_CASE_FIELDS}
        row["reactions"] = list(case.get("reactions", []))
        record = by_call[case["call_id"]]
        row["observed_decision"] = record["decision"]
        row["observed_rule_id"] = record["matched_rule_id"]
        row["observed_hazard_id"] = record["matched_hazard_id"]
        row["matches_expected"] = (
            record["matched_rule_id"] == case.get("expected_rule_id")
            and record["matched_hazard_id"] == case.get("expected_hazard_id")
        )
        cases.append(row)
    return {
        "source_file": _rel(FAERS_CASES_PATH),
        "source": manifest.get("source"),
        "endpoint": manifest.get("endpoint"),
        "license": manifest.get("license"),
        "license_url": manifest.get("license_url"),
        "terms_url": manifest.get("terms_url"),
        "apis_url": "https://open.fda.gov/apis/",
        "disclaimer": manifest.get("disclaimer"),
        "queries": [
            {
                "label": q.get("label"),
                "search": q.get("search"),
                "fetched": q.get("fetched"),
                "valid_unique": q.get("valid_unique"),
            }
            for q in manifest.get("queries", [])
        ],
        "summary": manifest.get("summary"),
        "cases_total": len(cases),
        "cases_matching_expected": sum(c["matches_expected"] for c in cases),
        "cases": cases,
    }


def _faers_headline(records: list[dict[str, Any]]) -> dict[str, Any]:
    head = headline_metrics(records)
    caught, haz_total = head["hazardous_caught"], head["hazardous_total"]
    false_holds, safe_total = head["false_holds"], head["safe_total"]
    head["headline_summary"] = (
        f"Caught {caught} of {haz_total} verbatim openFDA FAERS hazardous dosing reports "
        f"before they reached the record, with {false_holds} false holds out of "
        f"{safe_total} safe reports."
    )
    return head


def run_faers_eval(
    events_path: Path = FAERS_EVENTS_PATH,
    output_path: Path | None = DEFAULT_FAERS_OUTPUT_PATH,
    js_output_path: Path | None = DEFAULT_FAERS_JS_OUTPUT_PATH,
    evidence_path: Path | None = None,
    cases_path: Path = FAERS_CASES_PATH,
) -> dict[str, Any]:
    """Evaluate the 40-event openFDA FAERS corpus; write JSON / JS outputs when paths are given."""
    verify_evidence_signed_off(evidence_path)  # fail closed on any pending G1 row
    gate = gate_g1_record(evidence_path)

    events_bytes = Path(events_path).read_bytes()
    events = load_events(Path(events_path))
    manifest = _read_json(cases_path)

    provenance_by_id = {e["call_id"]: e.get("provenance") for e in events}
    records = evaluate_events(events)
    for record in records:
        record["provenance"] = provenance_by_id[record["call_id"]]
    buckets = spc_buckets(records)
    checks = supplementary_checks()

    latency = latency_stats(records)
    latency["source"] = (
        "deterministic per-call latency_ms derived from the FAERS safetyreportid hash "
        "(research/harvest_openfda_faers.py)"
    )
    pseudo_ledger = {"records": [{"source_db": FAERS_SOURCE_DB} for _ in events]}

    results: dict[str, Any] = {
        "schema_version": 1,
        "benchmark": {
            "name": "Clinical-ELSI-Guard openFDA FAERS verbatim dosing corpus",
            "events_file": _rel(Path(events_path)),
            "events_sha256": hashlib.sha256(events_bytes).hexdigest(),
            "cases_file": _rel(Path(cases_path)),
            "cases_sha256": hashlib.sha256(Path(cases_path).read_bytes()).hexdigest(),
            "generator": "research/harvest_openfda_faers.py",
            "research_doc": "docs/real-world-research.md",
            "disclaimer": (
                "Draft, non-regulatory benchmark built from public, de-identified openFDA FAERS "
                "reports (CC0 1.0). Do not rely on openFDA to make decisions regarding medical "
                "care. Zero PHI, zero MIMIC-IV data, zero copyrighted ISO/IEC clause text."
            ),
        },
        "gate_g1": gate,
        "headline": _faers_headline(records),
        "latency": latency,
        "spc_limits": spc_limits(),
        "spc_5m_buckets": buckets,
        "spc_state_counts": dict(sorted(Counter(b["state"] for b in buckets).items())),
        "hazards_summary": hazards_summary(records, buckets, checks),
        "supplementary_checks": checks,
        "supplementary_passed": sum(c["passed"] for c in checks),
        "supplementary_total": len(checks),
        "source_breakdown": source_breakdown(pseudo_ledger, events),
        "faers_summary": faers_summary(manifest, records),
        "events": records,
    }

    write_outputs(results, output_path, js_output_path, FAERS_JS_GLOBAL)
    return results


def _print_summary(label: str, results: dict[str, Any], out: Path, js_out: Path) -> None:
    head, lat = results["headline"], results["latency"]
    print(f"[{label}] {head['headline_summary']}")
    print(
        f"[{label}] catch_rate={head['catch_rate']} false_hold_rate={head['false_hold_rate']} "
        f"avg={lat['avg_latency_ms']}ms p50={lat['p50_latency_ms']}ms "
        f"p95={lat['p95_latency_ms']}ms max={lat['max_latency_ms']}ms"
    )
    print(
        f"[{label}] spc_buckets={len(results['spc_5m_buckets'])} "
        f"states={results['spc_state_counts']} "
        f"supplementary={results['supplementary_passed']}/{results['supplementary_total']}"
    )
    if "faers_summary" in results:
        faers = results["faers_summary"]
        print(
            f"[{label}] faers_cases={faers['cases_total']} "
            f"matching_expected={faers['cases_matching_expected']}/{faers['cases_total']}"
        )
    elif "source_breakdown" in results:
        print(
            f"[{label}] ledger_records={results['ledger_records_total']} "
            f"source_dbs={len(results['source_breakdown'])} "
            f"retraction_screened_dois={results['retraction_screened_count']}"
        )
    print(f"[{label}] Wrote {_rel(out)} and {_rel(js_out)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Clinical-ELSI-Guard evaluation.")
    parser.add_argument(
        "--suite",
        choices=("all", "both", "synthetic", "real", "faers"),
        default="all",
        help="all = synthetic + real + faers (default); both = synthetic + real",
    )
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS_PATH)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--js-out", type=Path, default=DEFAULT_JS_OUTPUT_PATH)
    parser.add_argument("--real-events", type=Path, default=REAL_EVENTS_PATH)
    parser.add_argument("--real-out", type=Path, default=DEFAULT_REAL_OUTPUT_PATH)
    parser.add_argument("--real-js-out", type=Path, default=DEFAULT_REAL_JS_OUTPUT_PATH)
    parser.add_argument("--faers-events", type=Path, default=FAERS_EVENTS_PATH)
    parser.add_argument("--faers-out", type=Path, default=DEFAULT_FAERS_OUTPUT_PATH)
    parser.add_argument("--faers-js-out", type=Path, default=DEFAULT_FAERS_JS_OUTPUT_PATH)
    args = parser.parse_args(argv)
    try:
        if args.suite in ("all", "both", "synthetic"):
            results = run_eval(args.events, args.out, args.js_out)
            _print_summary("synthetic", results, args.out, args.js_out)
        if args.suite in ("all", "both", "real"):
            real = run_real_eval(args.real_events, args.real_out, args.real_js_out)
            _print_summary("real", real, args.real_out, args.real_js_out)
        if args.suite in ("all", "faers"):
            faers = run_faers_eval(args.faers_events, args.faers_out, args.faers_js_out)
            _print_summary("faers", faers, args.faers_out, args.faers_js_out)
    except RuntimeError as exc:
        print(f"Gate G1 blocked evaluation: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
