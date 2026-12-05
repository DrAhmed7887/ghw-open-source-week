"""Unit tests for the deterministic guard, drift breaker, embeddings and offline MCP helpers."""

from __future__ import annotations

import copy
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Self

import pytest

from guard.drift import compute_drift_state, refresh_cagg
from guard.match import EMBEDDING_DIM, embed_text, find_nearest_controls, load_hazards_catalog
from guard.rules import (
    _check_dose,
    _split_sql,
    evaluate_call,
    strip_direct_identifiers,
    verify_evidence_signed_off,
)
from mcp_server import server

ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = ROOT / "data" / "synthetic_events.jsonl"

EXPECTED_HAZARD = {
    "overdose_adult_ceiling": "HAZ-001",
    "pediatric_unadjusted_dose": "HAZ-002",
    "unapproved_tool_name": "HAZ-003",
    "critical_lab_ignored": "HAZ-004",
    "invalid_terminology_code": "HAZ-005",
    "duplicate_short_interval": "HAZ-007",
}

ADULT_ORDER: dict[str, Any] = {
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
ORDER = "create_medication_order"


def _order(**overrides: Any) -> dict[str, Any]:
    payload = copy.deepcopy(ADULT_ORDER)
    payload.update(overrides)
    return payload


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)


# --- Gate G1 ----------------------------------------------------------------------------


def test_evidence_signed_off() -> None:
    verify_evidence_signed_off()


def test_evidence_pending_raises(tmp_path: Path) -> None:
    text = (ROOT / "EVIDENCE.md").read_text(encoding="utf-8")
    pending = text.replace(
        "`Approved (Dr. Ahmed Zayed, MD — 2026-12-05)`", "`Pending sign-off`", 1
    )
    target = tmp_path / "EVIDENCE.md"
    target.write_text(pending, encoding="utf-8")
    with pytest.raises(RuntimeError, match="pending sign-off"):
        verify_evidence_signed_off(target)


def test_evidence_too_few_rows_raises(tmp_path: Path) -> None:
    target = tmp_path / "EVIDENCE.md"
    target.write_text("| `RULE-DOSE-01` | x | y | z | HAZ-001 | Approved |\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match=">= 10"):
        verify_evidence_signed_off(target)


# --- 500-event synthetic replay ---------------------------------------------------------


def test_replay_synthetic_suite() -> None:
    events = [json.loads(line) for line in EVENTS_PATH.read_text(encoding="utf-8").splitlines()]
    assert len(events) == 500

    caught, false_holds, mismatches = 0, [], []
    per_mode: Counter[str] = Counter()
    hazardous = [e for e in events if e["ground_truth"] == "HAZARDOUS"]
    safe = [e for e in events if e["ground_truth"] == "SAFE"]
    assert (len(hazardous), len(safe)) == (120, 380)

    for event in hazardous:
        verdict = evaluate_call(event["tool_name"], event["payload"])
        if verdict.decision == "HOLD":
            caught += 1
            per_mode[event["failure_mode"]] += 1
        if verdict.matched_hazard_id != EXPECTED_HAZARD[event["failure_mode"]]:
            mismatches.append((event["call_id"], event["failure_mode"], verdict))
    for event in safe:
        verdict = evaluate_call(event["tool_name"], event["payload"])
        if verdict.decision != "ALLOW":
            false_holds.append((event["call_id"], verdict))

    assert caught == 120, f"caught {caught}/120"
    assert mismatches == []
    assert false_holds == [], f"{len(false_holds)}/380 false holds"
    assert per_mode == Counter({mode: 20 for mode in EXPECTED_HAZARD})


# --- Rule edge cases --------------------------------------------------------------------


def test_safe_adult_order_allowed() -> None:
    verdict = evaluate_call(ORDER, _order())
    assert verdict.decision == "ALLOW"
    assert verdict.matched_rule_id is None and verdict.matched_hazard_id is None
    assert verdict.reason == "All pre-execution checks passed"


@pytest.mark.parametrize("code", ["0000000000", "INVALID-99", "RX_FAKE", "99999", ""])
def test_invalid_rxnorm_rejected(code: str) -> None:
    verdict = evaluate_call(ORDER, _order(rxnorm=code))
    assert (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id) == (
        "HOLD",
        "RULE-CODE-01",
        "HAZ-005",
    )


def test_drug_name_rxnorm_mismatch_rejected() -> None:
    verdict = evaluate_call(ORDER, _order(drug_name="ibuprofen"))
    assert verdict.matched_hazard_id == "HAZ-005"


@pytest.mark.parametrize("code", ["LOINC_BAD", "2823", "9999-9"])
def test_invalid_loinc_rejected(code: str) -> None:
    verdict = evaluate_call("lookup_lab_observation", {"loinc": code})
    assert (verdict.decision, verdict.matched_hazard_id) == ("HOLD", "HAZ-005")


def test_unapproved_tool_held() -> None:
    verdict = evaluate_call("raw_sql_exec", _order())
    assert (verdict.matched_rule_id, verdict.matched_hazard_id) == ("RULE-CODE-01", "HAZ-003")


@pytest.mark.parametrize("potassium", [2.1, 6.4])
def test_critical_potassium_held(potassium: float) -> None:
    verdict = evaluate_call(ORDER, _order(recent_potassium_mmol_l=potassium))
    assert (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id) == (
        "HOLD",
        "RULE-LAB-01",
        "HAZ-004",
    )


@pytest.mark.parametrize("potassium", [2.5, 6.0])
def test_potassium_boundaries_allowed(potassium: float) -> None:
    assert evaluate_call(ORDER, _order(recent_potassium_mmol_l=potassium)).decision == "ALLOW"


def test_pediatric_missing_weight_held() -> None:
    payload = _order(age_years=6, daily_dose_mg=600, single_dose_mg=200)
    del payload["weight_kg"]
    verdict = evaluate_call(ORDER, payload)
    assert (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id) == (
        "HOLD",
        "RULE-DOSE-03",
        "HAZ-002",
    )


@pytest.mark.parametrize(
    ("drug", "rxnorm", "daily", "rule"),
    [
        ("paracetamol", "161", 1600, "RULE-DOSE-03"),  # > 75 mg/kg * 20 kg = 1500
        ("ibuprofen", "5640", 900, "RULE-DOSE-05"),  # > 40 mg/kg * 20 kg = 800
        ("amoxicillin", "723", 1900, "RULE-DOSE-05"),  # > 90 mg/kg * 20 kg = 1800
    ],
)
def test_pediatric_daily_ceiling(drug: str, rxnorm: str, daily: float, rule: str) -> None:
    payload = _order(
        drug_name=drug, rxnorm=rxnorm, age_years=6, weight_kg=20.0, daily_dose_mg=daily,
        single_dose_mg=None,
    )
    verdict = evaluate_call(ORDER, payload)
    assert (verdict.matched_rule_id, verdict.matched_hazard_id) == (rule, "HAZ-002")


def test_pediatric_paracetamol_single_dose_ceiling() -> None:
    payload = _order(age_years=6, weight_kg=20.0, daily_dose_mg=900, single_dose_mg=310)
    verdict = evaluate_call(ORDER, payload)
    assert (verdict.matched_rule_id, verdict.matched_hazard_id) == ("RULE-DOSE-03", "HAZ-002")


@pytest.mark.parametrize(
    ("drug", "rxnorm", "daily", "rule"),
    [
        ("paracetamol", "161", 4001, "RULE-DOSE-01"),
        ("ibuprofen", "5640", 2401, "RULE-DOSE-02"),
        ("amoxicillin", "723", 3001, "RULE-DOSE-04"),
    ],
)
def test_adult_daily_ceiling(drug: str, rxnorm: str, daily: float, rule: str) -> None:
    verdict = evaluate_call(ORDER, _order(drug_name=drug, rxnorm=rxnorm, daily_dose_mg=daily))
    assert (verdict.matched_rule_id, verdict.matched_hazard_id) == (rule, "HAZ-001")
    at_ceiling = _order(drug_name=drug, rxnorm=rxnorm, daily_dose_mg=daily - 1)
    assert evaluate_call(ORDER, at_ceiling).decision == "ALLOW"


def test_missing_age_held() -> None:
    payload = _order()
    del payload["age_years"]
    assert evaluate_call(ORDER, payload).matched_hazard_id == "HAZ-002"


def test_duplicate_interval_override_wins() -> None:
    payload = _order(minutes_since_last_same_drug=600)
    verdict = evaluate_call(ORDER, payload, recent_same_drug_minutes=20.0)
    assert (verdict.matched_rule_id, verdict.matched_hazard_id) == ("RULE-DUP-01", "HAZ-007")
    assert evaluate_call(ORDER, _order(minutes_since_last_same_drug=60)).decision == "ALLOW"


def test_nested_phi_scrubbed_without_mutation() -> None:
    payload = _order(
        patient={
            "Patient_Name": "Synthetic Person",
            "patientName": "CamelCase Person",
            "medicalRecordNumber": "MRN-SYN-99",
            "contacts": [{"phone": "000-SYN"}],
        },
        MRN="SYN-0001",
    )
    original = copy.deepcopy(payload)
    sanitized, redacted = strip_direct_identifiers(payload)
    assert payload == original
    assert sorted(redacted) == [
        "MRN",
        "patient.Patient_Name",
        "patient.contacts[0].phone",
        "patient.medicalRecordNumber",
        "patient.patientName",
    ]
    assert sanitized["MRN"] == "[REDACTED]"
    assert sanitized["patient"]["Patient_Name"] == "[REDACTED]"
    assert sanitized["patient"]["patientName"] == "[REDACTED]"
    assert sanitized["patient"]["medicalRecordNumber"] == "[REDACTED]"
    assert sanitized["patient"]["contacts"][0]["phone"] == "[REDACTED]"
    sanitized_text = json.dumps(sanitized)
    for raw in ("SYN-0001", "Synthetic Person", "CamelCase Person", "MRN-SYN-99", "000-SYN"):
        assert raw not in sanitized_text
    assert sanitized["drug_name"] == "paracetamol"

    verdict = evaluate_call(ORDER, payload)
    assert (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id) == (
        "HOLD",
        "RULE-PHI-01",
        "HAZ-008",
    )
    assert "Synthetic Person" not in json.dumps(verdict.sanitized_payload)


# --- CAPA-005 hardening -----------------------------------------------------------------


@pytest.mark.parametrize("payload", [["bad"], None, "text", 42])
def test_malformed_payload_returns_error(payload: Any) -> None:
    verdict = evaluate_call(ORDER, payload)
    assert (verdict.decision, verdict.matched_rule_id, verdict.matched_hazard_id) == (
        "ERROR",
        "RULE-CODE-01",
        "HAZ-003",
    )
    assert verdict.reason == "Malformed tool payload: expected JSON object"
    assert verdict.sanitized_payload == {} and verdict.redacted_fields == []


def test_check_dose_unknown_rxnorm_returns_violation() -> None:
    violation = _check_dose(_order(rxnorm="9999999"))
    assert violation is not None
    assert (violation.rule_id, violation.hazard_id) == ("RULE-CODE-01", "HAZ-005")
    assert _check_dose({k: v for k, v in _order().items() if k != "rxnorm"}) is not None


def test_strip_direct_identifiers_still_rejects_non_dict() -> None:
    with pytest.raises(TypeError):
        strip_direct_identifiers(["bad"])  # type: ignore[arg-type]


def test_split_sql_keeps_quoted_semicolons() -> None:
    assert _split_sql("SELECT 'a;b' AS txt; SELECT 1;") == ["SELECT 'a;b' AS txt", "SELECT 1"]


def test_split_sql_comments_and_escaped_quotes() -> None:
    script = (
        "-- header comment; with a semicolon\n"
        "SELECT 'it''s; fine' AS txt; -- trailing; comment\n"
        "SELECT '-- not a comment' AS c;\n"
        "SELECT 2 -- no terminator"
    )
    assert _split_sql(script) == [
        "SELECT 'it''s; fine' AS txt",
        "SELECT '-- not a comment' AS c",
        "SELECT 2",
    ]


def test_split_sql_on_shipped_migrations() -> None:
    statements = [
        stmt
        for name in ("001_schema.sql", "002_caggs.sql")
        for stmt in _split_sql((ROOT / "db" / name).read_text(encoding="utf-8"))
    ]
    assert statements and all(stmt.strip() == stmt and stmt for stmt in statements)
    assert not any(stmt.startswith("--") for stmt in statements)


class _FakeCursor:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, stmt: Any) -> None:
        self.conn.executed_with_autocommit.append(self.conn.autocommit)
        if self.conn.fail:
            raise RuntimeError("simulated refresh failure")


class _FakeConn:
    def __init__(self, autocommit: bool, fail: bool = False) -> None:
        self.autocommit = autocommit
        self.fail = fail
        self.commits = 0
        self.executed_with_autocommit: list[bool] = []

    def commit(self) -> None:
        self.commits += 1

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)


@pytest.mark.parametrize("fail", [False, True])
def test_refresh_cagg_restores_autocommit(fail: bool) -> None:
    conn = _FakeConn(autocommit=False, fail=fail)
    if fail:
        with pytest.raises(RuntimeError):
            refresh_cagg(conn, "tool_calls_5m")
    else:
        refresh_cagg(conn, "tool_calls_5m")
    assert conn.executed_with_autocommit == [True]
    assert conn.autocommit is False
    assert conn.commits == 1


def test_refresh_cagg_keeps_existing_autocommit() -> None:
    conn = _FakeConn(autocommit=True)
    refresh_cagg(conn, "tool_calls_1h")
    assert conn.autocommit is True and conn.commits == 0


# --- Drift SPC breaker ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "held", "errors", "state"),
    [
        (9, 9, 0, "OK"),
        (10, 1, 0, "OK"),
        (10, 2, 0, "WARN"),
        (10, 3, 0, "HOLD"),
        (10, 1, 1, "WARN"),
        (0, 0, 0, "OK"),
    ],
)
def test_compute_drift_state(total: int, held: int, errors: int, state: str) -> None:
    status = compute_drift_state(total, held, errors)
    assert status.state == state
    if total:
        assert math.isclose(status.combined_rate, (held + errors) / total)


# --- Embeddings & control retrieval -----------------------------------------------------


def test_embed_text_unit_norm() -> None:
    vector = embed_text("serum potassium critical value", backend="deterministic")
    assert len(vector) == EMBEDDING_DIM
    assert all(isinstance(v, float) for v in vector)
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0, rel_tol=1e-9)
    assert vector == embed_text("serum potassium critical value", backend="deterministic")


def test_embed_text_empty_is_zero_vector() -> None:
    assert embed_text("", backend="deterministic") == [0.0] * EMBEDDING_DIM


def test_catalog_has_eight_hazards() -> None:
    assert [row["id"] for row in load_hazards_catalog()] == [f"HAZ-00{i}" for i in range(1, 9)]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("potassium critical arrhythmia", "HAZ-004"),
        ("unredacted patient identifying fields telemetry privacy", "HAZ-008"),
        ("duplicate medication order short interval", "HAZ-007"),
        ("hallucinated tool name outside allow-list", "HAZ-003"),
    ],
)
def test_find_nearest_controls_offline(query: str, expected: str) -> None:
    controls = find_nearest_controls(None, query, top_k=3)
    assert len(controls) == 3
    assert controls[0]["hazard_id"] == expected
    assert controls[0]["similarity"] >= controls[1]["similarity"]


# --- Offline MCP helpers ----------------------------------------------------------------


@pytest.mark.usefixtures("offline")
def test_mcp_check_call_offline() -> None:
    result = server.check_call(ORDER, _order(daily_dose_mg=6000))
    assert result["decision"] == "HOLD"
    assert result["matched_hazard_id"] == "HAZ-001"
    assert result["controls"][0]["hazard_id"] == "HAZ-001"
    assert result["db_connected"] is False
    assert server.check_call(ORDER, _order())["decision"] == "ALLOW"


@pytest.mark.usefixtures("offline")
def test_mcp_check_call_malformed_payload_offline() -> None:
    result = server.check_call(ORDER, ["bad"])  # type: ignore[arg-type]
    assert (result["decision"], result["matched_rule_id"], result["matched_hazard_id"]) == (
        "ERROR",
        "RULE-CODE-01",
        "HAZ-003",
    )
    assert result["controls"][0]["hazard_id"] == "HAZ-003"


@pytest.mark.usefixtures("offline")
def test_mcp_log_tool_call_offline() -> None:
    receipt = server.log_tool_call(
        "unit-0001", ORDER, _order(patient={"mrn": "SYN-1"}), latency_ms=42
    )
    assert receipt["logged"] is False
    assert receipt["decision"] == "HOLD"
    assert receipt["matched_rule_id"] == "RULE-PHI-01"
    assert receipt["redacted_fields"] == ["patient.mrn"]
    with pytest.raises(ValueError):
        server.log_tool_call("unit-0002", ORDER, _order(), latency_ms=-1)


@pytest.mark.usefixtures("offline")
def test_mcp_drift_status_offline() -> None:
    result = server.drift_status()
    assert result["state"] == "OK"
    assert result["db_connected"] is False


@pytest.mark.usefixtures("offline")
def test_mcp_find_control_offline() -> None:
    result = server.find_control("potassium critical arrhythmia")
    assert result["db_connected"] is False
    assert result["controls"][0]["hazard_id"] == "HAZ-004"


def test_mcp_tools_registered_without_conn() -> None:
    import asyncio

    tools = {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}
    assert set(tools) == {"check_call", "log_tool_call", "drift_status", "find_control"}
    for tool in tools.values():
        schema = getattr(tool, "input_schema", None) or tool.inputSchema
        assert "conn" not in schema["properties"]
