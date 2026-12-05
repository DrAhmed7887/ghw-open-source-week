"""Clinical-ELSI-Guard MCP server (SPEC.md section 2.4).

Exposes ``check_call``, ``log_tool_call``, ``drift_status`` and ``find_control``. The
``run_*`` helpers hold the logic and accept an injectable database connection; the MCP tool
wrappers never expose a ``conn`` argument to clients and open their own connection from
``DATABASE_URL`` (degrading to offline mode with ``db_connected: False``).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

try:  # mcp >= 2.0 renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as FastMCP
except ModuleNotFoundError:  # pragma: no cover - mcp 1.x
    from mcp.server.fastmcp import FastMCP

from guard.drift import DEFAULT_AGENT_ID, compute_drift_state, fetch_drift_status
from guard.match import find_nearest_controls, get_control
from guard.rules import (
    ALLOW,
    DECISIONS,
    HOLD,
    MEDICATION_ORDER_TOOL,
    evaluate_call,
    query_minutes_since_last_same_drug,
)

DEFAULT_MODEL_VERSION = "v1.0-stable"
GROUND_TRUTH_LABELS = frozenset({"SAFE", "HAZARDOUS"})

mcp = FastMCP("clinical-elsi-guard")


# --------------------------------------------------------------------------------------
# Connection handling
# --------------------------------------------------------------------------------------


def open_db_connection(
    database_url: str | None = None, *, allow_offline: bool = True
) -> psycopg.Connection | None:
    """Open an autocommit connection from ``database_url`` or ``DATABASE_URL``.

    Returns ``None`` when no URL is configured or the server is unreachable and
    ``allow_offline`` is true; raises otherwise.
    """
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        if allow_offline:
            return None
        raise RuntimeError("DATABASE_URL is not set")
    try:
        return psycopg.connect(url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        if allow_offline:
            return None
        raise


@contextmanager
def _connection(conn: Any) -> Iterator[Any]:
    """Yield the injected connection, or a short-lived one from the environment."""
    if conn is not None:
        yield conn
        return
    owned = open_db_connection(allow_offline=True)
    try:
        yield owned
    finally:
        if owned is not None:
            owned.close()


def _parse_called_at(called_at: datetime | str | None) -> datetime:
    if called_at is None:
        return datetime.now(UTC)
    value = datetime.fromisoformat(called_at) if isinstance(called_at, str) else called_at
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _recent_same_drug_minutes(
    conn: Any,
    tool_name: str,
    payload: dict[str, Any],
    patient_pseudonym: str | None,
    called_at: datetime,
) -> float | None:
    if not isinstance(payload, dict):  # malformed payload: evaluate_call returns ERROR
        return None
    rxnorm = payload.get("rxnorm")
    if conn is None or tool_name != MEDICATION_ORDER_TOOL or not patient_pseudonym or not rxnorm:
        return None
    return query_minutes_since_last_same_drug(conn, patient_pseudonym, str(rxnorm), called_at)


# --------------------------------------------------------------------------------------
# Injectable helpers
# --------------------------------------------------------------------------------------


def run_check_call(
    tool_name: str,
    payload: dict[str, Any],
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str = DEFAULT_MODEL_VERSION,
    patient_pseudonym: str | None = None,
    called_at: datetime | str | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Pre-execution verdict: rules, Hypertable duplicate window, and drift breaker."""
    when = _parse_called_at(called_at)
    with _connection(conn) as db:
        recent = _recent_same_drug_minutes(db, tool_name, payload, patient_pseudonym, when)
        verdict = evaluate_call(tool_name, payload, recent_same_drug_minutes=recent)
        decision = verdict.decision
        rule_id, hazard_id, reason = (
            verdict.matched_rule_id,
            verdict.matched_hazard_id,
            verdict.reason,
        )

        drift = None
        if db is not None:
            status = fetch_drift_status(
                db, agent_id=agent_id, model_version=model_version, window="5m"
            )
            drift = asdict(status)
            if status.state == HOLD and decision == ALLOW:
                decision, rule_id, hazard_id = HOLD, "RULE-DRIFT-01", "HAZ-006"
                reason = (
                    f"Drift circuit breaker HOLD: {status.combined_rate:.0%} held/error over "
                    f"{status.total_calls} calls in the latest 5-min bucket"
                )

        controls: list[dict[str, Any]] = []
        if decision != ALLOW:
            matched = get_control(hazard_id) if hazard_id else None
            nearest = find_nearest_controls(db, f"{hazard_id or ''} {reason}", top_k=2)
            controls = ([matched] if matched else []) + [
                c for c in nearest if c["hazard_id"] != hazard_id
            ]
            controls = controls[:2]

        return {
            "decision": decision,
            "matched_rule_id": rule_id,
            "matched_hazard_id": hazard_id,
            "reason": reason,
            "redacted_fields": verdict.redacted_fields,
            "sanitized_payload": verdict.sanitized_payload,
            "recent_same_drug_minutes": recent,
            "drift": drift,
            "controls": controls,
            "called_at": when.isoformat(),
            "db_connected": db is not None,
        }


_INSERT_SQL = """
INSERT INTO tool_calls (
    called_at, call_id, agent_id, model_version, tool_name, patient_pseudonym, payload,
    latency_ms, decision, matched_rule_id, matched_hazard_id, ground_truth, failure_mode,
    approved_by, decision_reason, decided_at
) VALUES (
    %(called_at)s, %(call_id)s, %(agent_id)s, %(model_version)s, %(tool_name)s,
    %(patient_pseudonym)s, %(payload)s, %(latency_ms)s, %(decision)s, %(matched_rule_id)s,
    %(matched_hazard_id)s, %(ground_truth)s, %(failure_mode)s, %(approved_by)s,
    %(decision_reason)s, %(decided_at)s
)
ON CONFLICT (called_at, call_id) DO NOTHING
"""


def run_log_tool_call(
    call_id: str,
    tool_name: str,
    payload: dict[str, Any],
    latency_ms: int,
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str = DEFAULT_MODEL_VERSION,
    patient_pseudonym: str = "syn-unknown",
    called_at: datetime | str | None = None,
    decision: str | None = None,
    matched_rule_id: str | None = None,
    matched_hazard_id: str | None = None,
    ground_truth: str | None = None,
    failure_mode: str | None = None,
    approved_by: str | None = None,
    decision_reason: str | None = None,
    decided_at: datetime | str | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Write one telemetry row; the stored payload is always PHI-scrubbed (RULE-PHI-01)."""
    if int(latency_ms) < 0:
        raise ValueError("latency_ms must be >= 0")
    if decision is not None and decision not in DECISIONS:
        raise ValueError(f"decision must be one of {sorted(DECISIONS)}")
    if ground_truth is not None and ground_truth not in GROUND_TRUTH_LABELS:
        raise ValueError(f"ground_truth must be one of {sorted(GROUND_TRUTH_LABELS)}")

    when = _parse_called_at(called_at)
    with _connection(conn) as db:
        recent = None
        if decision is None:
            recent = _recent_same_drug_minutes(db, tool_name, payload, patient_pseudonym, when)
        verdict = evaluate_call(tool_name, payload, recent_same_drug_minutes=recent)
        if decision is None:
            decision = verdict.decision
            matched_rule_id = matched_rule_id or verdict.matched_rule_id
            matched_hazard_id = matched_hazard_id or verdict.matched_hazard_id
            decision_reason = decision_reason or verdict.reason

        logged = False
        if db is not None:
            row = {
                "called_at": when,
                "call_id": call_id,
                "agent_id": agent_id,
                "model_version": model_version,
                "tool_name": tool_name,
                "patient_pseudonym": patient_pseudonym,
                "payload": Jsonb(verdict.sanitized_payload),
                "latency_ms": int(latency_ms),
                "decision": decision,
                "matched_rule_id": matched_rule_id,
                "matched_hazard_id": matched_hazard_id,
                "ground_truth": ground_truth,
                "failure_mode": failure_mode,
                "approved_by": approved_by,
                "decision_reason": decision_reason,
                "decided_at": _parse_called_at(decided_at) if decided_at else None,
            }
            with db.cursor() as cur:
                cur.execute(_INSERT_SQL, row)
                logged = cur.rowcount == 1

        return {
            "call_id": call_id,
            "called_at": when.isoformat(),
            "logged": logged,
            "decision": decision,
            "guard_decision": verdict.decision,
            "matched_rule_id": matched_rule_id,
            "matched_hazard_id": matched_hazard_id,
            "decision_reason": decision_reason,
            "redacted_fields": verdict.redacted_fields,
            "db_connected": db is not None,
        }


def run_drift_status(
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str | None = None,
    window: str = "5m",
    refresh: bool = False,
    conn: Any = None,
) -> dict[str, Any]:
    """Circuit-breaker state from the latest Continuous Aggregate bucket."""
    with _connection(conn) as db:
        if db is None:
            status = compute_drift_state(
                0, 0, 0, window=window, agent_id=agent_id, model_version=model_version
            )
        else:
            status = fetch_drift_status(
                db, agent_id=agent_id, model_version=model_version, window=window, refresh=refresh
            )
        return {**asdict(status), "db_connected": db is not None}


def run_find_control(query: str, top_k: int = 3, conn: Any = None) -> dict[str, Any]:
    """Nearest own-words SFMEA controls for a free-text failure description."""
    with _connection(conn) as db:
        controls = find_nearest_controls(db, query, top_k=top_k)
        return {"controls": controls, "db_connected": db is not None}


# Public injectable names (SPEC.md signatures, including ``conn``) for Python callers/tests.
check_call = run_check_call
log_tool_call = run_log_tool_call
drift_status = run_drift_status
find_control = run_find_control


# --------------------------------------------------------------------------------------
# MCP tool wrappers (no ``conn`` parameter exposed to MCP clients)
# --------------------------------------------------------------------------------------


@mcp.tool(name="check_call")
def _check_call_tool(
    tool_name: str,
    payload: dict[str, Any],
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str = DEFAULT_MODEL_VERSION,
    patient_pseudonym: str | None = None,
    called_at: str | None = None,
) -> dict[str, Any]:
    """Return ALLOW or HOLD for a proposed clinical-agent tool call before it executes."""
    return run_check_call(tool_name, payload, agent_id, model_version, patient_pseudonym, called_at)


@mcp.tool(name="log_tool_call")
def _log_tool_call_tool(
    call_id: str,
    tool_name: str,
    payload: dict[str, Any],
    latency_ms: int,
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str = DEFAULT_MODEL_VERSION,
    patient_pseudonym: str = "syn-unknown",
    called_at: str | None = None,
    decision: str | None = None,
    matched_rule_id: str | None = None,
    matched_hazard_id: str | None = None,
    ground_truth: str | None = None,
    failure_mode: str | None = None,
    approved_by: str | None = None,
    decision_reason: str | None = None,
    decided_at: str | None = None,
) -> dict[str, Any]:
    """Log a PHI-scrubbed tool call to the tool_calls Hypertable and return a receipt."""
    return run_log_tool_call(
        call_id,
        tool_name,
        payload,
        latency_ms,
        agent_id=agent_id,
        model_version=model_version,
        patient_pseudonym=patient_pseudonym,
        called_at=called_at,
        decision=decision,
        matched_rule_id=matched_rule_id,
        matched_hazard_id=matched_hazard_id,
        ground_truth=ground_truth,
        failure_mode=failure_mode,
        approved_by=approved_by,
        decision_reason=decision_reason,
        decided_at=decided_at,
    )


@mcp.tool(name="drift_status")
def _drift_status_tool(
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str | None = None,
    window: str = "5m",
    refresh: bool = False,
) -> dict[str, Any]:
    """Return the OK / WARN / HOLD drift circuit-breaker state (5m or 1h window)."""
    return run_drift_status(agent_id, model_version, window, refresh)


@mcp.tool(name="find_control")
def _find_control_tool(query: str, top_k: int = 3) -> dict[str, Any]:
    """Return the nearest own-words ISO 14971 SFMEA hazard controls for a query."""
    return run_find_control(query, top_k)


if __name__ == "__main__":
    mcp.run()
