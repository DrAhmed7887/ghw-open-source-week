# Clinical-ELSI-Guard

Runtime clinical AI agent telemetry & `ISO 14971` SFMEA hazard/drift guardrail built on **Tiger Cloud** (`Hypertables`, `Continuous Aggregates`, `pgvector`, and `MCP`).

> **Status:** Step 3 (PDCA Cycle 3, Gate G3): deterministic evaluation suite (`eval/run_eval.py` → `eval/results.json`), static judge console (`web/judge.html`), and `CAPA-005` hardening (malformed payloads return `ERROR`, quote-aware SQL splitting, `refresh_cagg` restores `autocommit`). Step 2 delivered the pre-execution guard (`guard/`), FastMCP server (`mcp_server/server.py`), `pytest` unit + live TimescaleDB integration suite, and hardened GitHub Actions CI on `timescale/timescaledb-ha:pg16`. Gate G1 is signed off in [EVIDENCE.md](EVIDENCE.md) (10/10 rules approved by Dr. Ahmed Zayed, MD).

## Headline result

On the fixed-seed synthetic suite (`sim/generate.py`, seed `42`, 500 calls):

> **Caught 120 of 120 injected hazardous clinical-agent tool calls before they reached the record, with 0 false holds out of 380 safe calls.**

| Metric | Value |
| :--- | :--- |
| Hazardous calls caught | `120 / 120` (catch rate `1.0`) |
| False holds on safe calls | `0 / 380` (false-hold rate `0.0`) |
| Synthetic per-call latency | avg `159.44 ms`, p50 `160 ms`, p95 `266 ms`, max `280 ms` (nearest-rank) |
| Supplementary checks | `6 / 6` (`HAZ-008` nested identifier scrubbing ×3, malformed payload `ERROR` ×3) |
| 5-minute drift buckets | 25 buckets: `WARN` 18, `HOLD` 7, `OK` 0 |

Latency figures are the synthetic `latency_ms` values recorded in the trace, not guard execution time. Every 5-minute bucket trips the breaker because the suite injects hazards at 24% (120/500), above the 15% warning limit; the chart shows the breaker responding to that load, not a calibrated production baseline.

## Quick Start
```bash
uv sync --python 3.12 --extra dev
uv run --python 3.12 ruff check .
uv run --python 3.12 pytest -v
uv run --python 3.12 python eval/run_eval.py      # regenerates eval/results.json + web/results_data.js
uv run --python 3.12 python -m mcp_server.server
```

`eval/run_eval.py` fails closed: it calls `verify_evidence_signed_off()` first and refuses to run while any `EVIDENCE.md` rule is `Pending sign-off`. Its outputs are byte-deterministic (sorted keys, no wall-clock fields, no absolute paths), and CI regenerates them and fails on any `git diff`.

### Judge console (`/judge`)

Open `web/judge.html` directly (`file://`, data comes from `web/results_data.js`) or serve the project root and browse to `/web/judge.html` (data is fetched from `../eval/results.json`):

```bash
python -m http.server 8000   # then open http://localhost:8000/web/judge.html
```

It has four bands: the headline scorecard with the Gate G1 sign-off record, the 5-minute SPC `p`-chart with the 15% warning and 30% upper control limits, the `ISO 14971` SFMEA Pareto and control matrix, and the audit log with a clinician `HOLD` queue. Sign-offs are kept in the browser's local storage and can be downloaded with **Export signed decisions**.

Live TimescaleDB tests run when `DATABASE_URL` points at a reachable `timescaledb-ha:pg16` instance (default `postgresql://postgres:postgres@localhost:5432/clinical_elsi_guard`); otherwise they skip. Set `REQUIRE_TIMESCALE=1` (as CI does) to make an unreachable database fail the run. The MCP tools degrade to offline mode (`db_connected: false`) when no database is configured.

Embeddings default to a zero-network deterministic 384-dim feature-hashing backend; set `EMBEDDING_BACKEND=minilm` and install the `embeddings` extra to use `sentence-transformers/all-MiniLM-L6-v2`.

## Layout
| Path | Purpose |
| :--- | :--- |
| `guard/rules.py` | Gate G1 check, PHI scrubbing (`RULE-PHI-01`), allow-list & terminology (`RULE-CODE-01`, incl. malformed-payload `ERROR`), critical lab (`RULE-LAB-01`), dosing (`RULE-DOSE-01..05`), duplicate window (`RULE-DUP-01`), SQL migrations |
| `guard/drift.py` | `RULE-DRIFT-01` circuit breaker over the `tool_calls_5m` / `tool_calls_1h` Continuous Aggregates |
| `guard/match.py` | 384-dim embeddings and `pgvector` nearest SFMEA control retrieval |
| `mcp_server/server.py` | MCP tools (`check_call`, `log_tool_call`, `drift_status`, `find_control`) |
| `sim/generate.py` | Seeded synthetic trace generator (500 events, 120 hazardous) |
| `eval/run_eval.py` | Deterministic evaluation: headline metric, latency, SFMEA Pareto, 5-minute SPC buckets, supplementary checks |
| `eval/results.json` | Committed evaluation output (regenerated and diff-checked in CI) |
| `web/judge.html` | Static, zero-build judge console; `web/results_data.js` is the `file://` data bundle |
| `tests/` | Unit replay of all 500 events, evaluation determinism tests, live TimescaleDB integration tests |

See [SPEC.md](SPEC.md) for the pre-committed headline metric, [EVIDENCE.md](EVIDENCE.md) for threshold sources, and [catalog/hazards.yaml](catalog/hazards.yaml) for the own-words SFMEA catalog. Quality governance, RACI, traceability and open CAPAs live in [docs/pdca-qms.md](docs/pdca-qms.md).

## License

Released under the [Apache License 2.0](LICENSE).

> All material here is a draft, non-regulatory synthetic benchmark (zero PHI, zero MIMIC-IV data, zero copyrighted ISO/IEC clause text).
