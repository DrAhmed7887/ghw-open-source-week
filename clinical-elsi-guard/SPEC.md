# Clinical-ELSI-Guard — Specification

> **Headline Metric (pre-committed):** *Caught `X` of `N` injected hazardous clinical-agent tool calls before they reached the record, with `Y` false holds out of `M` safe calls* — measured on a fixed-seed synthetic trace suite (`sim/generate.py` → `eval/run_eval.py` → `eval/results.json`).

<!-- prettier-ignore -->
> [!IMPORTANT]
> Draft evidence-preparation and synthetic engineering benchmark material for authorized human physician review — non-regulatory, non-certified, zero PHI, and zero copyrighted ISO/IEC clause text. Only Dr. Ahmed Zayed, MD may authorize sign-off on `EVIDENCE.md` before running `eval/run_eval.py`.

## 1. Roles & Workflow
- **Buyer:** Clinical-AI safety officer / health-IT lead overseeing a medication-order or clinical-documentation AI agent.
- **Judge:** Evaluates the deterministic catch rate, false-hold rate, and live/static audit trail on `/judge` (`web/judge.html`).
- **Human-Approval Step:** Any tool call flagged `HOLD` (rule violation or `Continuous Aggregate` drift threshold) is paused before execution and queued for clinician sign-off (`approved_by`, `decision_reason` free-text rationale, `decided_at`), with the nearest `ISO 14971` SFMEA control surfaced via `pgvector`.

## 2. Core Architecture (Tiger Cloud Native)
1. **Event Telemetry (`db/001_schema.sql`):** Every agent tool call is logged to a Timescale `Hypertable` (`tool_calls`) with timestamp, agent ID, tool name, payload summary, latency, rule outcome (`ALLOW` / `HOLD` / `ERROR`), ground-truth/clinician label, and clinician sign-off audit fields (`approved_by`, `decision_reason`, `decided_at`).
2. **Drift & Error Rollups (`db/002_caggs.sql`):** 5-minute and 1-hour `Continuous Aggregates` compute rolling `hold_rate`, `error_rate`, `avg_latency_ms`, and `max_latency_ms` to drive `OK` / `WARN` / `HOLD` circuit-breaker states (while exact `p95_latency_ms` is computed at read time / in `eval/run_eval.py`).
3. **Hazard & Control Retrieval (`catalog/hazards.yaml` + `pgvector`):** Own-words SFMEA rows (`severity × probability`, control measure, clause reference) embedded once with a local `MiniLM` model (`384`-dim) and queried via `pgvector`.
4. **MCP Interface (`mcp_server/server.py`):** Exposes `log_tool_call`, `check_call`, `drift_status`, and `find_control` via FastMCP.

## 3. Guardrails & Non-Goals
- **Two evaluation tracks, both deterministic and diff-checked in CI:**
  - **Synthetic baseline:** `500` seeded events in `data/synthetic_events.jsonl` (`sim/generate.py`, seed `42`) → `eval/run_eval.py` → `eval/results.json` + `web/results_data.js`.
  - **Real-world public benchmark (Cycle 5):** `120` provenance-grounded events in `data/real_world_events.jsonl` (`research/build_real_dataset.py`, `80` SAFE / `40` HAZARDOUS) → `eval/run_eval.py` → `eval/real_results.json` + `web/real_results_data.js`. Every event cites a live-verified record in `research/evidence_ledger.json` and `data/regulatory_formulary.json`, sourced from public open-access regulatory and literature services: PubMed, Europe PMC, ClinicalTrials.gov, arXiv, Web of Science, Hugging Face `openlifescienceai/medmcqa` & `qiaojin/PubMedQA`, NLM RxNav, NIH DailyMed, and Spain AEMPS CIMA. Method, licenses and retraction screening: [docs/real-world-research.md](docs/real-world-research.md).
- **No patient data on either track:** Zero real patient data (PHI), zero MIMIC-IV data, zero paywalled PDFs. Tool-call payloads are seeded; only public metadata (identifiers, titles, licenses, approved label thresholds) is grounded in external sources, harvested once into committed snapshots, so evaluation makes zero network calls.
- **Copyright boundary:** `ISO 14971` and `IEC 62304` are paid standards; `catalog/hazards.yaml` uses **own-words descriptions** and cites **clause numbers only**.
- **Non-commercial:** Pure Apache-2.0 open-source research/educational build (`Independent Researcher, Valencia, Spain`).
- **Limits:** Hosted live MCP server is out of free-tier scope; judges inspect the reproducible `eval/results.json` and `eval/real_results.json` + static `web/judge.html` (dataset switch for both tracks) + local/CI `timescaledb-ha` run.
