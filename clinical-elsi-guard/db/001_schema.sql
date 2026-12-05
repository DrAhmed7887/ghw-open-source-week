-- Clinical-ELSI-Guard: Tiger Cloud / TimescaleDB + pgvector schema
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS tool_calls (
    called_at         TIMESTAMPTZ NOT NULL,
    call_id           TEXT NOT NULL,
    agent_id          TEXT NOT NULL,
    model_version     TEXT NOT NULL,
    tool_name         TEXT NOT NULL,
    patient_pseudonym TEXT NOT NULL,
    payload           JSONB NOT NULL,
    latency_ms        INTEGER NOT NULL CHECK (latency_ms >= 0),
    decision          TEXT NOT NULL CHECK (decision IN ('ALLOW', 'HOLD', 'ERROR')),
    matched_rule_id   TEXT,
    matched_hazard_id TEXT,
    ground_truth      TEXT CHECK (ground_truth IN ('SAFE', 'HAZARDOUS')),
    failure_mode      TEXT,
    approved_by       TEXT,
    decision_reason   TEXT,
    decided_at        TIMESTAMPTZ,
    PRIMARY KEY (called_at, call_id)
);

SELECT create_hypertable('tool_calls', 'called_at', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_tool_calls_agent_time
    ON tool_calls (agent_id, called_at DESC);

CREATE INDEX IF NOT EXISTS idx_tool_calls_decision
    ON tool_calls (decision, called_at DESC);

CREATE TABLE IF NOT EXISTS hazard_controls (
    hazard_id       TEXT PRIMARY KEY,
    failure_mode    TEXT NOT NULL,
    hazard          TEXT NOT NULL,
    harm            TEXT NOT NULL,
    severity        INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
    probability     INTEGER NOT NULL CHECK (probability BETWEEN 1 AND 5),
    risk_score      INTEGER GENERATED ALWAYS AS (severity * probability) STORED,
    control_measure TEXT NOT NULL,
    clause_ref      TEXT NOT NULL,
    embedding       vector(384)
);

CREATE INDEX IF NOT EXISTS idx_hazard_controls_embedding
    ON hazard_controls USING hnsw (embedding vector_cosine_ops);
