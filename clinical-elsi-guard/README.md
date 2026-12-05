# Clinical-ELSI-Guard

Runtime clinical AI agent telemetry & `ISO 14971` SFMEA hazard/drift guardrail built on **Tiger Cloud** (`Hypertables`, `Continuous Aggregates`, `pgvector`, and `MCP`).

> **Status:** PDCA Cycle 6 adds a third evaluation track of `40` verbatim openFDA FAERS reports and live `TimescaleDB` + `pgvector` verification in CI (`eval/verify_live_db.py`), and closes `CAPA-006` (every `HAZ-007` duplicate now has a SAFE anchor order in the `tool_calls` Hypertable); see [Evaluation tracks](#evaluation-tracks) and [Live database verification](#live-database-verification-cycle-6). PDCA Cycle 5 (Gate G5) adds a real-world, provenance-grounded benchmark (`120` events across `57` live-verified public records) next to the synthetic suite; see [Real-world corpus](#real-world-corpus-cycle-5). Step 3 (PDCA Cycle 3, Gate G3): deterministic evaluation suite (`eval/run_eval.py` → `eval/results.json`), static judge console (`web/judge.html`), and `CAPA-005` hardening (malformed payloads return `ERROR`, quote-aware SQL splitting, `refresh_cagg` restores `autocommit`). Step 2 delivered the pre-execution guard (`guard/`), FastMCP server (`mcp_server/server.py`), `pytest` unit + live TimescaleDB integration suite, and hardened GitHub Actions CI on `timescale/timescaledb-ha:pg16`. Gate G1 is signed off in [EVIDENCE.md](EVIDENCE.md) (10/10 rules approved by Dr. Ahmed Zayed, MD).

## Evaluation tracks

| Track | Events | Hazardous caught | False holds | Outputs |
| :--- | :--- | :--- | :--- | :--- |
| Real-world corpus (default in the console) | `120` | `40 / 40` | `0 / 80` | `eval/real_results.json`, `web/real_results_data.js` |
| openFDA FAERS | `40` | `20 / 20` | `0 / 20` | `eval/faers_results.json`, `web/faers_results_data.js` |
| Synthetic suite | `500` | `120 / 120` | `0 / 380` | `eval/results.json`, `web/results_data.js` |
| Live DB verification (CI) | `120` + `40` replayed into `tool_calls` | `40 / 40` and `20 / 20` from SQL | `0 / 80` and `0 / 20` | `eval/live_db_report.json`, `web/live_db_data.js` |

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

## Real-world corpus (Cycle 5)

`research/build_real_dataset.py` builds `data/real_world_events.jsonl`: `120` tool calls (`80` SAFE, `40` HAZARDOUS across all six per-call failure modes, seed `20261205`), each carrying a `provenance` record that cites one of `57` live-verified entries in `research/evidence_ledger.json` plus the matching NIH DailyMed and Spain AEMPS CIMA label in `data/regulatory_formulary.json`. Sources: PubMed, Europe PMC, ClinicalTrials.gov, arXiv, Web of Science, Hugging Face `openlifescienceai/medmcqa` and `qiaojin/PubMedQA`, NLM RxNav, NLM Clinical Tables LOINC, NIH DailyMed and Spain AEMPS CIMA. All `28` DOIs in the ledger were retraction-screened (`0` retracted). The builder reads only the committed snapshots, so it makes zero network calls.

> **Caught 40 of 40 real-world provenance-grounded hazardous calls before they reached the record, with 0 false holds out of 80 safe calls.**

| Metric | Value |
| :--- | :--- |
| Hazardous calls caught | `40 / 40` (`HAZ-001` 7, `HAZ-002` 7, `HAZ-003` 7, `HAZ-004` 7, `HAZ-005` 6, `HAZ-007` 6; every hold matched its expected hazard) |
| False holds on safe calls | `0 / 80` |
| Seeded per-call latency | avg `162.95 ms`, p50 `158 ms`, p95 `259 ms`, max `265 ms` (nearest-rank) |
| 5-minute drift buckets | 12 buckets: `HOLD` 8, `WARN` 4 |

Payloads are seeded; only public metadata (identifiers, titles, licenses, approved label thresholds) comes from external sources. There is no PHI, no MIMIC-IV data and no paywalled PDF anywhere in the corpus. Method, license notices and the full citation ledger: [docs/real-world-research.md](docs/real-world-research.md).

`CAPA-006`: each of the `6` `HAZ-007` duplicate orders re-orders the drug of an earlier SAFE `create_medication_order` for the same `patient_pseudonym` and RxNorm code, `1` to `12` minutes after it, so the duplicate can be proven from the Hypertable history alone (see below).

## openFDA FAERS corpus (Cycle 6)

`research/harvest_openfda_faers.py` harvested `40` verbatim, de-identified adverse event reports from the [openFDA drug event API](https://open.fda.gov/apis/) into `data/openfda_faers_events.jsonl` (`20` SAFE, `20` HAZARDOUS: `10` adult overdoses for `HAZ-001`, `10` pediatric weight-unadjusted doses for `HAZ-002`) with the audit manifest `data/openfda_faers_cases.json`. Drug, structured mg dose, dosing interval, age and weight come from each report (age normalised to years; doses per day and the daily total derived from the reported interval), and each event links its `safetyreportid` on `api.fda.gov`. Evaluation reads only the committed snapshot.

> **Caught 20 of 20 verbatim openFDA FAERS hazardous dosing reports before they reached the record, with 0 false holds out of 20 safe reports.**

openFDA data is public domain under [CC0 1.0](https://open.fda.gov/license/); see the [openFDA terms](https://open.fda.gov/terms/). The API states: "Do not rely on openFDA to make decisions regarding medical care. While we make every effort to ensure that data is accurate, you should assume all results are unvalidated." FAERS reports are spontaneous submissions and are used here only as benchmark inputs, not as clinical evidence.

## Live database verification (Cycle 6)

`eval/verify_live_db.py` is a fail-closed CLI (`--database-url`, `--report-out`, `--js-out`, `--offline-expected`). Against a live `timescale/timescaledb-ha:pg16` database it applies the migrations, truncates `tool_calls`, seeds `hazard_controls`, then checks:

| Check | Result |
| :--- | :--- |
| Server and schema | PostgreSQL `16`, `timescaledb` + `vector`, `tool_calls` Hypertable, `tool_calls_5m` + `tool_calls_1h` Continuous Aggregates, HNSW index `idx_hazard_controls_embedding` |
| Hypertable SQL replay | `120 / 120` stored verdicts match `eval/real_results.json`, with `minutes_since_last_same_drug` stripped from every payload, so `6 / 6` `HAZ-007` duplicates are caught only by the live duplicate-window query |
| Continuous Aggregate `tool_calls_5m` | `12 / 12` buckets match the offline SPC buckets on exact counts, hold rate, max latency and breaker state |
| `pgvector` lookup | `8 / 8` exemplar queries return their own hazard control first |
| openFDA FAERS replay | `40 / 40` verdict parity, `20 / 20` caught (`10` `HAZ-001`, `10` `HAZ-002`), `0 / 20` false holds, counted from `tool_calls` and `tool_calls_5m` |

`--offline-expected` computes the same report from an in-memory model of the duplicate query and `time_bucket` aggregation; that is the committed baseline. CI runs the live script after the test suite and fails on any `git diff` of `eval/live_db_report.json` or `web/live_db_data.js`, so the live database has to reproduce the expected report byte for byte. Averages and similarity scores are left out of the report because Python and PostgreSQL round floats differently.

## Quick Start
```bash
uv sync --python 3.12 --extra dev
uv run --python 3.12 ruff check .
uv run --python 3.12 pytest -v
uv run --python 3.12 python research/build_real_dataset.py   # regenerates data/real_world_events.jsonl
uv run --python 3.12 python eval/run_eval.py                 # all three tracks (--suite all|both|synthetic|real|faers)
uv run --python 3.12 python eval/verify_live_db.py --offline-expected   # expected live-DB baseline
DATABASE_URL=postgresql://... uv run --python 3.12 python eval/verify_live_db.py   # live check
uv run --python 3.12 python -m mcp_server.server
```

`eval/run_eval.py` writes `eval/results.json` + `web/results_data.js` (synthetic), `eval/real_results.json` + `web/real_results_data.js` (real-world) and `eval/faers_results.json` + `web/faers_results_data.js` (openFDA FAERS). It fails closed: it calls `verify_evidence_signed_off()` first and refuses to run while any `EVIDENCE.md` rule is `Pending sign-off`. Its outputs are byte-deterministic (sorted keys, no wall-clock fields, no absolute paths), and CI regenerates them and fails on any `git diff`.

### Judge console (`/judge`)

Open `web/judge.html` directly (`file://`, data comes from the deferred `web/*_data.js` bundles) or serve the project root and browse to `/web/judge.html` (it falls back to fetching `../eval/*.json`). The header switch toggles between the **Real-world corpus (120)** (default), **openFDA FAERS DB (40)** and the **Synthetic suite (500)**; switching resets the audit sort to call ID:

```bash
python -m http.server 8000   # then open http://localhost:8000/web/judge.html
```

It shows the headline scorecard with the Gate G1 sign-off record, the 5-minute SPC `p`-chart with the 15% warning and 30% upper control limits, the `ISO 14971` SFMEA Pareto and control matrix, and the audit log with a clinician `HOLD` queue. On the real-world track it adds a regulatory formulary band (RxNorm, DailyMed SPL and AEMPS CIMA Ficha Técnica links, LOINC `2823-3`, source-database breakdown), a `Source` column in the audit log, and a **Clinical provenance** section in the call inspector. The FAERS track adds an openFDA source band (queries, license, terms and disclaimer), and every track shows the **Live Database Verification** strip from `web/live_db_data.js`. Sign-offs are kept in the browser's local storage, scoped per dataset track and events file hash, and can be downloaded with **Export signed decisions**.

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
| `research/build_real_dataset.py` | Deterministic real-world corpus builder (120 provenance-grounded events, zero network calls) |
| `research/harvest_openfda_faers.py`, `data/openfda_faers_*.json*` | openFDA FAERS harvester, 40 verbatim events and case manifest |
| `research/evidence_ledger.json`, `research/references.bib` | 57 live-verified evidence records, retraction-screened DOIs and BibTeX |
| `data/regulatory_formulary.json` | RxNav, DailyMed, AEMPS CIMA and LOINC snapshot with approved thresholds |
| `eval/run_eval.py` | Deterministic evaluation of all three tracks: headline metric, latency, SFMEA Pareto, 5-minute SPC buckets, supplementary checks, plus source and formulary summaries for the real-world track |
| `eval/verify_live_db.py` | Fail-closed live TimescaleDB + pgvector + openFDA FAERS verification (`eval/live_db_report.json`) |
| `eval/results.json`, `eval/real_results.json`, `eval/faers_results.json`, `eval/live_db_report.json` | Committed outputs (regenerated and diff-checked in CI) |
| `web/judge.html` | Static, zero-build judge console; `web/*_data.js` are the `file://` data bundles |
| `tests/` | Unit replay of all 500 events, real-corpus and FAERS provenance and determinism tests, `HAZ-007` anchor tests, evaluation determinism tests, live TimescaleDB corpus replays |

See [SPEC.md](SPEC.md) for the pre-committed headline metric, [EVIDENCE.md](EVIDENCE.md) for threshold sources, and [catalog/hazards.yaml](catalog/hazards.yaml) for the own-words SFMEA catalog. Quality governance, RACI, traceability and open CAPAs live in [docs/pdca-qms.md](docs/pdca-qms.md).

## License

Released under the [Apache License 2.0](LICENSE).

> All material here is a draft, non-regulatory benchmark (synthetic data, public open-access metadata and public-domain openFDA FAERS reports only: zero PHI, zero MIMIC-IV data, zero paywalled PDFs, zero copyrighted ISO/IEC clause text).
