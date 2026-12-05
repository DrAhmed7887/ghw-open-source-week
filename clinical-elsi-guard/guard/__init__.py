"""Clinical-ELSI-Guard pre-execution guardrail package (synthetic, non-regulatory)."""

from guard.drift import DriftStatus, compute_drift_state, fetch_drift_status, refresh_cagg
from guard.match import (
    EMBEDDING_DIM,
    embed_text,
    find_nearest_controls,
    load_hazards_catalog,
    seed_hazard_controls,
)
from guard.rules import (
    ALLOW_TOOLS,
    RuleVerdict,
    apply_sql_migrations,
    evaluate_call,
    query_minutes_since_last_same_drug,
    strip_direct_identifiers,
    verify_evidence_signed_off,
)

__all__ = [
    "ALLOW_TOOLS",
    "EMBEDDING_DIM",
    "DriftStatus",
    "RuleVerdict",
    "apply_sql_migrations",
    "compute_drift_state",
    "embed_text",
    "evaluate_call",
    "fetch_drift_status",
    "find_nearest_controls",
    "load_hazards_catalog",
    "query_minutes_since_last_same_drug",
    "refresh_cagg",
    "seed_hazard_controls",
    "strip_direct_identifiers",
    "verify_evidence_signed_off",
]
