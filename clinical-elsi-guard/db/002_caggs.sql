-- Clinical-ELSI-Guard: Continuous Aggregates for drift & error telemetry

CREATE MATERIALIZED VIEW IF NOT EXISTS tool_calls_5m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('5 minutes', called_at) AS bucket,
    agent_id,
    model_version,
    COUNT(*) AS total_calls,
    COUNT(*) FILTER (WHERE decision = 'HOLD') AS held_calls,
    COUNT(*) FILTER (WHERE decision = 'ERROR') AS error_calls,
    AVG(latency_ms)::DOUBLE PRECISION AS avg_latency_ms,
    MAX(latency_ms) AS max_latency_ms
FROM tool_calls
GROUP BY bucket, agent_id, model_version
WITH NO DATA;

SELECT add_continuous_aggregate_policy(
    'tool_calls_5m',
    start_offset => INTERVAL '2 hours',
    end_offset   => INTERVAL '1 minute',
    schedule_interval => INTERVAL '1 minute',
    if_not_exists => TRUE
);

CREATE MATERIALIZED VIEW IF NOT EXISTS tool_calls_1h
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', called_at) AS bucket,
    agent_id,
    model_version,
    COUNT(*) AS total_calls,
    COUNT(*) FILTER (WHERE decision = 'HOLD') AS held_calls,
    COUNT(*) FILTER (WHERE decision = 'ERROR') AS error_calls,
    AVG(latency_ms)::DOUBLE PRECISION AS avg_latency_ms,
    MAX(latency_ms) AS max_latency_ms
FROM tool_calls
GROUP BY bucket, agent_id, model_version
WITH NO DATA;

SELECT add_continuous_aggregate_policy(
    'tool_calls_1h',
    start_offset => INTERVAL '2 days',
    end_offset   => INTERVAL '5 minutes',
    schedule_interval => INTERVAL '5 minutes',
    if_not_exists => TRUE
);
