"""RULE-DRIFT-01 / HAZ-006: SPC p-chart circuit breaker over TimescaleDB Continuous Aggregates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from psycopg import sql

DRIFT_MIN_CALLS = 10
DRIFT_WARN_RATE = 0.15
DRIFT_HOLD_RATE = 0.30
DEFAULT_AGENT_ID = "med-order-agent-v1"

WINDOW_VIEWS: dict[str, str] = {"5m": "tool_calls_5m", "1h": "tool_calls_1h"}
CAGG_VIEWS = frozenset(WINDOW_VIEWS.values())


@dataclass(frozen=True)
class DriftStatus:
    """Circuit-breaker state for one agent over the latest Continuous Aggregate bucket."""

    state: str
    total_calls: int
    held_calls: int
    error_calls: int
    hold_rate: float
    error_rate: float
    combined_rate: float
    avg_latency_ms: float
    max_latency_ms: int
    window: str
    agent_id: str
    model_version: str | None


def compute_drift_state(
    total_calls: int,
    held_calls: int,
    error_calls: int,
    avg_latency_ms: float = 0.0,
    max_latency_ms: int = 0,
    *,
    window: str = "5m",
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str | None = None,
) -> DriftStatus:
    """Map bucket counts to ``OK`` / ``WARN`` / ``HOLD`` (WARN >= 15%, HOLD >= 30%, n >= 10)."""
    total = max(int(total_calls), 0)
    held = max(int(held_calls), 0)
    errors = max(int(error_calls), 0)
    hold_rate = held / total if total else 0.0
    error_rate = errors / total if total else 0.0
    combined = (held + errors) / total if total else 0.0

    if total < DRIFT_MIN_CALLS:
        state = "OK"
    elif combined >= DRIFT_HOLD_RATE:
        state = "HOLD"
    elif combined >= DRIFT_WARN_RATE:
        state = "WARN"
    else:
        state = "OK"

    return DriftStatus(
        state=state,
        total_calls=total,
        held_calls=held,
        error_calls=errors,
        hold_rate=hold_rate,
        error_rate=error_rate,
        combined_rate=combined,
        avg_latency_ms=float(avg_latency_ms or 0.0),
        max_latency_ms=int(max_latency_ms or 0),
        window=window,
        agent_id=agent_id,
        model_version=model_version,
    )


def _view_for_window(window: str) -> str:
    try:
        return WINDOW_VIEWS[window]
    except KeyError as exc:
        raise ValueError(f"window must be one of {sorted(WINDOW_VIEWS)}, got {window!r}") from exc


def refresh_cagg(conn: Any, view_name: str = "tool_calls_5m") -> None:
    """Refresh an allow-listed Continuous Aggregate over its full range.

    ``CALL refresh_continuous_aggregate`` cannot run inside a transaction block, so autocommit
    is switched on for the call and the caller's previous mode is restored afterwards
    (CAPA-005).
    """
    if view_name not in CAGG_VIEWS:
        raise ValueError(f"view_name must be one of {sorted(CAGG_VIEWS)}, got {view_name!r}")
    previous = conn.autocommit
    if not previous:
        conn.commit()
        conn.autocommit = True
    stmt = sql.SQL("CALL refresh_continuous_aggregate({}, NULL, NULL)").format(
        sql.Literal(view_name)
    )
    try:
        with conn.cursor() as cur:
            cur.execute(stmt)
    finally:
        if not previous:
            conn.autocommit = previous


_LATEST_BUCKET_SQL = """
WITH latest AS (
    SELECT max(bucket) AS bucket
    FROM {view}
    WHERE agent_id = %(agent_id)s
      AND (%(model_version)s::text IS NULL OR model_version = %(model_version)s::text)
      AND total_calls > 0
)
SELECT
    COALESCE(SUM(v.total_calls), 0)::bigint AS total_calls,
    COALESCE(SUM(v.held_calls), 0)::bigint AS held_calls,
    COALESCE(SUM(v.error_calls), 0)::bigint AS error_calls,
    COALESCE(SUM(v.avg_latency_ms * v.total_calls) / NULLIF(SUM(v.total_calls), 0), 0)
        AS avg_latency_ms,
    COALESCE(MAX(v.max_latency_ms), 0) AS max_latency_ms
FROM {view} AS v
JOIN latest AS l ON v.bucket = l.bucket
WHERE v.agent_id = %(agent_id)s
  AND (%(model_version)s::text IS NULL OR v.model_version = %(model_version)s::text)
"""


def fetch_drift_status(
    conn: Any,
    agent_id: str = DEFAULT_AGENT_ID,
    model_version: str | None = None,
    window: str = "5m",
    refresh: bool = False,
) -> DriftStatus:
    """Drift state for the most recent non-empty bucket (summed across versions if None)."""
    view = _view_for_window(window)
    if refresh:
        refresh_cagg(conn, view)
    query = sql.SQL(_LATEST_BUCKET_SQL).format(view=sql.Identifier(view))
    with conn.cursor() as cur:
        cur.execute(query, {"agent_id": agent_id, "model_version": model_version})
        row = cur.fetchone()
    total, held, errors, avg_latency, max_latency = row if row else (0, 0, 0, 0.0, 0)
    return compute_drift_state(
        int(total),
        int(held),
        int(errors),
        float(avg_latency),
        int(max_latency),
        window=window,
        agent_id=agent_id,
        model_version=model_version,
    )
