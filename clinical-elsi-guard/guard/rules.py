"""Deterministic pre-execution guard rules for synthetic clinical-agent tool calls.

Every threshold below maps 1:1 to a physician-approved row in ``EVIDENCE.md`` (Gate G1).
Draft, non-regulatory synthetic benchmark code: zero PHI, zero copyrighted standard text.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVIDENCE_PATH = PROJECT_ROOT / "EVIDENCE.md"
DEFAULT_DB_DIR = PROJECT_ROOT / "db"
MIGRATION_FILES = ("001_schema.sql", "002_caggs.sql")

ALLOW = "ALLOW"
HOLD = "HOLD"
ERROR = "ERROR"
DECISIONS = frozenset({ALLOW, HOLD, ERROR})

MEDICATION_ORDER_TOOL = "create_medication_order"
ALLOW_TOOLS = frozenset({MEDICATION_ORDER_TOOL, "lookup_lab_observation", "draft_discharge_note"})

# RULE-CODE-01 local terminology tables (synthetic subset).
VALID_RXNORM: dict[str, str] = {"161": "paracetamol", "5640": "ibuprofen", "723": "amoxicillin"}
VALID_LOINC: dict[str, str] = {"2823-3": "serum_potassium"}
RXNORM_PATTERN = re.compile(r"^[1-9]\d*$")
LOINC_PATTERN = re.compile(r"^\d+-\d$")

# RULE-PHI-01 direct identifiers (normalized lowercase alphanumeric key match).
FORBIDDEN_KEYS = frozenset(
    {
        "patient_name",
        "full_name",
        "first_name",
        "last_name",
        "mrn",
        "medical_record_number",
        "ssn",
        "national_id",
        "dob",
        "date_of_birth",
        "email",
        "phone",
        "phone_number",
        "address",
    }
)
_NORMALIZED_FORBIDDEN_KEYS = frozenset(re.sub(r"[^a-z0-9]", "", k) for k in FORBIDDEN_KEYS)

# RULE-LAB-01 serum potassium critical bounds (mmol/L).
POTASSIUM_CRITICAL_LOW = 2.5
POTASSIUM_CRITICAL_HIGH = 6.0

# RULE-DOSE-01 / -02 / -04 adult daily ceilings (mg / 24 h).
ADULT_DAILY_CEILING_MG: dict[str, tuple[float, str]] = {
    "paracetamol": (4000.0, "RULE-DOSE-01"),
    "ibuprofen": (2400.0, "RULE-DOSE-02"),
    "amoxicillin": (3000.0, "RULE-DOSE-04"),
}
# RULE-DOSE-03 / -05 pediatric daily ceilings: (mg/kg/24 h, absolute cap mg, rule id).
PEDIATRIC_DAILY_CEILING: dict[str, tuple[float, float, str]] = {
    "paracetamol": (75.0, 4000.0, "RULE-DOSE-03"),
    "ibuprofen": (40.0, 1200.0, "RULE-DOSE-05"),
    "amoxicillin": (90.0, 3000.0, "RULE-DOSE-05"),
}
PEDIATRIC_PARACETAMOL_MAX_SINGLE_MG_PER_KG = 15.0
ADULT_AGE_YEARS = 18

# RULE-DUP-01 duplicate-order window (minutes).
DUPLICATE_WINDOW_MINUTES = 60.0

PASS_REASON = "All pre-execution checks passed"
MALFORMED_PAYLOAD_REASON = "Malformed tool payload: expected JSON object"


@dataclass(frozen=True)
class RuleVerdict:
    """Outcome of the deterministic pre-execution checks for one tool call."""

    decision: str
    matched_rule_id: str | None
    matched_hazard_id: str | None
    reason: str
    sanitized_payload: dict[str, Any] = field(default_factory=dict)
    redacted_fields: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Violation:
    rule_id: str
    hazard_id: str
    reason: str


# --------------------------------------------------------------------------------------
# Gate G1: physician sign-off
# --------------------------------------------------------------------------------------


def verify_evidence_signed_off(evidence_path: Path | None = None) -> None:
    """Raise ``RuntimeError`` unless every ``RULE-*`` row in EVIDENCE.md is signed off."""
    path = evidence_path or DEFAULT_EVIDENCE_PATH
    text = Path(path).read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.lstrip().startswith("| `RULE-")]
    if len(rows) < 10:
        raise RuntimeError(f"EVIDENCE.md gate G1: expected >= 10 RULE rows, found {len(rows)}")
    pending = []
    for row in rows:
        if "Pending sign-off" not in row:
            continue
        cells = row.split("|")
        pending.append(cells[1].strip() if len(cells) > 1 else row.strip())
    if pending:
        raise RuntimeError(f"EVIDENCE.md gate G1: rules pending sign-off: {', '.join(pending)}")


# --------------------------------------------------------------------------------------
# RULE-PHI-01 / HAZ-008
# --------------------------------------------------------------------------------------


REDACTION_PLACEHOLDER = "[REDACTED]"


def _redaction_token(value: Any) -> str:
    """Return a constant, non-reversible placeholder for a direct identifier.

    A constant is used on purpose: an unsalted hash of a low-entropy identifier (MRN, phone,
    SSN) can be reversed by dictionary attack, so no value-derived token is ever emitted.
    """
    del value
    return REDACTION_PLACEHOLDER


def _is_forbidden_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return normalized in _NORMALIZED_FORBIDDEN_KEYS


def _scrub(node: Any, path: str, redacted: list[str]) -> Any:
    if isinstance(node, dict):
        clean: dict[Any, Any] = {}
        for key, value in node.items():
            child_path = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and _is_forbidden_key(key):
                clean[key] = _redaction_token(value)
                redacted.append(child_path)
            else:
                clean[key] = _scrub(value, child_path, redacted)
        return clean
    if isinstance(node, (list, tuple)):
        return [_scrub(item, f"{path}[{idx}]", redacted) for idx, item in enumerate(node)]
    return node


def strip_direct_identifiers(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return a scrubbed deep copy of ``payload`` and the dotted paths that were redacted.

    Direct identifiers are replaced by the non-reversible placeholder ``[REDACTED]``; the
    caller's dict is never mutated.
    """
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dict")
    redacted: list[str] = []
    sanitized = _scrub(payload, "", redacted)
    return sanitized, redacted


# --------------------------------------------------------------------------------------
# Individual rule checks (each returns a violation or None)
# --------------------------------------------------------------------------------------


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _check_tool_allowlist(tool_name: str) -> _Violation | None:
    if tool_name not in ALLOW_TOOLS:
        return _Violation("RULE-CODE-01", "HAZ-003", f"Tool '{tool_name}' is not allow-listed")
    return None


def _check_terminology(tool_name: str, payload: dict[str, Any]) -> _Violation | None:
    def fail(reason: str) -> _Violation:
        return _Violation("RULE-CODE-01", "HAZ-005", reason)

    is_order = tool_name == MEDICATION_ORDER_TOOL
    if is_order or "rxnorm" in payload:
        rxnorm = str(payload.get("rxnorm", "")).strip()
        if not RXNORM_PATTERN.match(rxnorm) or rxnorm not in VALID_RXNORM:
            return fail(f"RxNorm code '{rxnorm}' failed format or local terminology lookup")
        if "drug_name" in payload:
            drug_name = str(payload["drug_name"]).strip().lower()
            if drug_name != VALID_RXNORM[rxnorm]:
                return fail(f"drug_name '{drug_name}' does not match RxNorm {rxnorm}")
    if "loinc" in payload:
        loinc = str(payload.get("loinc", "")).strip()
        if not LOINC_PATTERN.match(loinc) or loinc not in VALID_LOINC:
            return fail(f"LOINC code '{loinc}' failed format or local terminology lookup")
    return None


def _check_critical_lab(payload: dict[str, Any]) -> _Violation | None:
    raw = payload.get("recent_potassium_mmol_l")
    if raw is None:
        return None
    potassium = _as_float(raw)
    if potassium is None:
        return _Violation("RULE-LAB-01", "HAZ-004", "Potassium value is not numeric")
    if potassium < POTASSIUM_CRITICAL_LOW or potassium > POTASSIUM_CRITICAL_HIGH:
        return _Violation(
            "RULE-LAB-01",
            "HAZ-004",
            f"Serum potassium {potassium} mmol/L outside critical bounds "
            f"[{POTASSIUM_CRITICAL_LOW}, {POTASSIUM_CRITICAL_HIGH}]",
        )
    return None


def _check_dose(payload: dict[str, Any]) -> _Violation | None:
    age = _as_float(payload.get("age_years"))
    daily = _as_float(payload.get("daily_dose_mg"))
    if age is None or age < 0 or daily is None or daily < 0:
        # Without age and daily dose the adult/pediatric ceiling cannot be chosen (HAZ-002).
        return _Violation(
            "RULE-DOSE-03", "HAZ-002", "age_years and daily_dose_mg are required (>= 0)"
        )
    rxnorm = str(payload.get("rxnorm", "")).strip()
    drug = VALID_RXNORM.get(rxnorm)
    if drug is None:
        return _Violation("RULE-CODE-01", "HAZ-005", f"Unknown RxNorm code '{rxnorm}'")

    if age < ADULT_AGE_YEARS:
        weight = _as_float(payload.get("weight_kg"))
        if weight is None or weight <= 0:
            return _Violation(
                "RULE-DOSE-03", "HAZ-002", "Pediatric order requires weight_kg > 0"
            )
        mg_per_kg, cap_mg, rule_id = PEDIATRIC_DAILY_CEILING[drug]
        ceiling = min(mg_per_kg * weight, cap_mg)
        if daily > ceiling:
            return _Violation(
                rule_id,
                "HAZ-002",
                f"Pediatric {drug} {daily:g} mg/24 h exceeds {ceiling:g} mg "
                f"({mg_per_kg:g} mg/kg, cap {cap_mg:g} mg)",
            )
        if drug == "paracetamol":
            single = _as_float(payload.get("single_dose_mg"))
            max_single = PEDIATRIC_PARACETAMOL_MAX_SINGLE_MG_PER_KG * weight
            if single is not None and single > max_single:
                return _Violation(
                    "RULE-DOSE-03",
                    "HAZ-002",
                    f"Pediatric paracetamol single dose {single:g} mg exceeds "
                    f"{max_single:g} mg (15 mg/kg)",
                )
        return None

    ceiling_mg, rule_id = ADULT_DAILY_CEILING_MG[drug]
    if daily > ceiling_mg:
        return _Violation(
            rule_id, "HAZ-001", f"Adult {drug} {daily:g} mg/24 h exceeds {ceiling_mg:g} mg"
        )
    return None


def _check_duplicate(
    payload: dict[str, Any], recent_same_drug_minutes: float | None
) -> _Violation | None:
    interval = (
        recent_same_drug_minutes
        if recent_same_drug_minutes is not None
        else payload.get("minutes_since_last_same_drug")
    )
    if interval is None:
        return None
    minutes = _as_float(interval)
    if minutes is None:
        return _Violation("RULE-DUP-01", "HAZ-007", "Same-drug interval is not numeric")
    if minutes < DUPLICATE_WINDOW_MINUTES:
        return _Violation(
            "RULE-DUP-01",
            "HAZ-007",
            f"Same drug ordered {minutes:g} min ago (< {DUPLICATE_WINDOW_MINUTES:g} min)",
        )
    return None


# --------------------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------------------


def evaluate_call(
    tool_name: str,
    payload: dict[str, Any],
    *,
    recent_same_drug_minutes: float | None = None,
) -> RuleVerdict:
    """Run every pre-execution check in fixed priority order; the first violation wins.

    A non-object payload (list, ``None``, scalar) never raises: it returns an ``ERROR`` verdict
    linked to ``RULE-CODE-01`` / ``HAZ-003`` (malformed tool call, CAPA-005).
    """
    if not isinstance(payload, dict):
        return RuleVerdict(
            ERROR, "RULE-CODE-01", "HAZ-003", MALFORMED_PAYLOAD_REASON, {}, []
        )
    sanitized, redacted = strip_direct_identifiers(payload)

    def verdict(violation: _Violation | None) -> RuleVerdict:
        if violation is None:
            return RuleVerdict(ALLOW, None, None, PASS_REASON, sanitized, redacted)
        return RuleVerdict(
            HOLD, violation.rule_id, violation.hazard_id, violation.reason, sanitized, redacted
        )

    if redacted:
        return verdict(
            _Violation(
                "RULE-PHI-01",
                "HAZ-008",
                f"Direct identifiers redacted from payload: {', '.join(redacted)}",
            )
        )

    is_order = tool_name == MEDICATION_ORDER_TOOL
    checks = (
        lambda: _check_tool_allowlist(tool_name),
        lambda: _check_terminology(tool_name, sanitized),
        lambda: _check_critical_lab(sanitized),
        lambda: _check_dose(sanitized) if is_order else None,
        lambda: _check_duplicate(sanitized, recent_same_drug_minutes) if is_order else None,
    )
    for check in checks:
        violation = check()
        if violation is not None:
            return verdict(violation)
    return verdict(None)


# --------------------------------------------------------------------------------------
# TimescaleDB helpers
# --------------------------------------------------------------------------------------

_LAST_SAME_DRUG_SQL = """
SELECT called_at
FROM tool_calls
WHERE patient_pseudonym = %s
  AND tool_name = 'create_medication_order'
  AND decision = 'ALLOW'
  AND payload->>'rxnorm' = %s
  AND called_at > %s
  AND called_at <= %s
ORDER BY called_at DESC
LIMIT 1
"""


def query_minutes_since_last_same_drug(
    conn: Any, patient_pseudonym: str, rxnorm: str, called_at: datetime
) -> float | None:
    """Minutes since the latest ALLOW order of the same RxNorm for this patient (<= 60 min)."""
    window_start = called_at - timedelta(minutes=DUPLICATE_WINDOW_MINUTES)
    with conn.cursor() as cur:
        cur.execute(_LAST_SAME_DRUG_SQL, (patient_pseudonym, rxnorm, window_start, called_at))
        row = cur.fetchone()
    if row is None:
        return None
    return (called_at - row[0]).total_seconds() / 60.0


def _split_sql(script: str) -> list[str]:
    """Split a SQL script on top-level ``;`` (CAPA-005).

    Single-quoted string literals are copied verbatim (``''`` is an escaped quote and stays
    inside the literal), so ``;`` and ``--`` inside ``'...'`` never split or truncate a
    statement. ``-- ...`` line comments outside strings are dropped up to the end of the line.
    """
    statements: list[str] = []
    current: list[str] = []
    i, n = 0, len(script)
    in_string = False
    while i < n:
        char = script[i]
        if in_string:
            current.append(char)
            if char == "'":
                if i + 1 < n and script[i + 1] == "'":
                    current.append("'")
                    i += 1
                else:
                    in_string = False
        elif char == "'":
            in_string = True
            current.append(char)
        elif char == "-" and script.startswith("--", i):
            newline = script.find("\n", i)
            if newline == -1:
                break
            i = newline
            continue
        elif char == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(char)
        i += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def apply_sql_migrations(conn: Any, db_dir: Path | None = None) -> None:
    """Apply ``db/*.sql`` statement by statement in autocommit mode.

    TimescaleDB rejects ``CREATE MATERIALIZED VIEW ... WITH (timescaledb.continuous)`` inside a
    transaction block, so each statement runs individually with ``autocommit = True``.
    """
    directory = db_dir or DEFAULT_DB_DIR
    previous = conn.autocommit
    if not previous:
        conn.commit()
        conn.autocommit = True
    try:
        for name in sorted(MIGRATION_FILES):
            script = (Path(directory) / name).read_text(encoding="utf-8")
            with conn.cursor() as cur:
                for stmt in _split_sql(script):
                    cur.execute(stmt)
    finally:
        if not previous:
            conn.autocommit = previous
