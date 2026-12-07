# Clinical-ELSI-Guard

[![CI](https://github.com/DrAhmed7887/ghw-open-source-week/actions/workflows/ci.yml/badge.svg)](https://github.com/DrAhmed7887/ghw-open-source-week/actions/workflows/ci.yml)
[![Judge Console on GitHub Pages](https://github.com/DrAhmed7887/ghw-open-source-week/actions/workflows/pages.yml/badge.svg)](https://drahmed7887.github.io/ghw-open-source-week/web/judge.html)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](clinical-elsi-guard/LICENSE)

Clinical-ELSI-Guard is an open-source runtime guardrail that checks every clinical AI agent tool call against clinician-signed `ISO 14971` style hazard rules before it reaches the record, holding unsafe dosing, lab, terminology, duplicate and privacy failures for clinician sign-off. Every call is logged to a `TimescaleDB` Hypertable whose Continuous Aggregates drive a drift circuit breaker, and `pgvector` surfaces the nearest hazard control for each hold.

**[Open the Live Interactive Judge Console](https://drahmed7887.github.io/ghw-open-source-week/web/judge.html)** (landing page: <https://drahmed7887.github.io/ghw-open-source-week/>)

## Verified evaluation summary

Every figure below is read from a committed, byte-deterministic output that CI regenerates and diff-checks on each push.

| Track | Hazardous caught | False holds | p95 latency | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Real-world provenance corpus** (`120` calls, [`eval/real_results.json`](clinical-elsi-guard/eval/real_results.json)) | **`40 / 40`** (`100.0%`) | **`0 / 80`** (`0.0%`) | `259 ms` | `57` live-verified records across `11` public biomedical and regulatory sources; `28 / 28` DOIs verified non-retracted |
| **openFDA FAERS clinical cohort** (`40` verbatim FDA cases, [`eval/faers_results.json`](clinical-elsi-guard/eval/faers_results.json)) | **`20 / 20`** (`100.0%`) | **`0 / 20`** (`0.0%`) | `215 ms` | `10` pediatric `52.9-191.2 mg/kg/day` (`HAZ-002`) and `10` adult `5,000-60,000 mg/day` (`HAZ-001`) overdoses |
| **Seeded synthetic trace** (`500` calls, [`eval/results.json`](clinical-elsi-guard/eval/results.json)) | **`120 / 120`** (`100.0%`) | **`0 / 380`** (`0.0%`) | `266 ms` | `sim/generate.py`, seed `42` |
| **Live `TimescaleDB + pgvector` SQL verification** (`timescale/timescaledb-ha:pg16`, [`eval/live_db_report.json`](clinical-elsi-guard/eval/live_db_report.json)) | **`12 / 12`** checks `LIVE-01..LIVE-12` pass | n/a | n/a | **`106`** pytest tests pass in CI (run at `89d9750`) with `REQUIRE_TIMESCALE=1` |

The live database check proves the guard from SQL alone:

- **`6 / 6` `HAZ-007` duplicates caught purely via Hypertable SQL** after every `minutes_since_last_same_drug` payload hint is stripped.
- **`12 / 12` `tool_calls_5m` Continuous Aggregate buckets** match the offline SPC buckets on counts, hold rate, max latency and breaker state.
- **`8 / 8` `pgvector` HNSW** nearest-control lookups rank their own hazard control first.
- openFDA FAERS replay: `40 / 40` verdict parity, `20 / 20` caught (`10` `HAZ-001`, `10` `HAZ-002`), `0 / 20` false holds, counted from `tool_calls` and `tool_calls_5m`.

Latencies are the seeded or derived per-call `latency_ms` values recorded in each trace (nearest-rank p95), not guard execution time.

## Architecture

```mermaid
flowchart LR
    A["AI Agent Tool Call"] --> B["check_call / log_tool_call<br/>(FastMCP + guard/rules.py)"]
    B -->|ALLOW| C["Execute + Log"]
    B -->|"HOLD / ERROR"| D["Clinician Sign-Off<br/>+ pgvector HAZ-001..008 Control"]
    C --> E["TimescaleDB Hypertable<br/>(tool_calls)"]
    D --> E
    E --> F["Continuous Aggregates<br/>(tool_calls_5m, tool_calls_1h)"]
    F --> G["RULE-DRIFT-01<br/>Circuit Breaker"]
    G -.->|"WARN / HOLD state"| B
```

## Reproducible quickstart

```bash
cd clinical-elsi-guard
uv sync --python 3.12 --extra dev
uv run --python 3.12 pytest -q                                   # live DB tests skip without DATABASE_URL
uv run --python 3.12 python eval/run_eval.py --suite all          # regenerates all three tracks
uv run --python 3.12 python eval/verify_live_db.py --offline-expected
python -m http.server 8000   # then open http://localhost:8000/ (redirects to web/judge.html)
```

`web/judge.html` also opens directly from disk: its data ships in the `web/*_data.js` bundles. To run the live checks, point `DATABASE_URL` at a `timescale/timescaledb-ha:pg16` instance and run `uv run --python 3.12 python eval/verify_live_db.py`.

## Documentation and governance

| Document | Purpose |
| :--- | :--- |
| [`SPEC.md`](clinical-elsi-guard/SPEC.md) | Pre-committed headline metric, architecture and non-goals |
| [`EVIDENCE.md`](clinical-elsi-guard/EVIDENCE.md) | Gate G1 clinician sign-off record and threshold sources |
| [`catalog/hazards.yaml`](clinical-elsi-guard/catalog/hazards.yaml) | Own-words SFMEA hazard catalog (`HAZ-001..008`, clause numbers only) |
| [`docs/real-world-research.md`](clinical-elsi-guard/docs/real-world-research.md) | Real-world corpus method, licenses, retraction screening and citation ledger |
| [`docs/pdca-qms.md`](clinical-elsi-guard/docs/pdca-qms.md) | PDCA quality management, RACI, traceability and CAPA log |
| [`docs/reviews/`](clinical-elsi-guard/docs/reviews/) | Independent cross-model gate audits for each PDCA cycle |
| [`clinical-elsi-guard/README.md`](clinical-elsi-guard/README.md) | Full project README: tracks, live verification, layout |

## Boundaries and open-data notices

- **Zero PHI, zero MIMIC-IV data, zero copyrighted ISO/IEC clause text.** Tool-call payloads are seeded; the hazard catalog uses own-words descriptions and cites clause numbers only. This is a draft, non-regulatory research benchmark, not a certified medical device.
- **openFDA:** FAERS reports come from the [openFDA drug event API](https://open.fda.gov/apis/) and are public domain under [CC0 1.0](https://open.fda.gov/license/); see the [openFDA terms](https://open.fda.gov/terms/). openFDA states: "Do not rely on openFDA to make decisions regarding medical care." FAERS reports are spontaneous submissions, used here only as benchmark inputs, not as clinical evidence.
- **Literature and registry metadata:** The real-world corpus cites public metadata (identifiers, titles, licenses) from PubMed, Europe PMC, ClinicalTrials.gov and arXiv, plus NLM RxNav, NLM Clinical Tables LOINC, NIH DailyMed, Spain AEMPS CIMA, Web of Science and Hugging Face datasets. Each record keeps its source URL and license; no paywalled full text is redistributed. See [`docs/real-world-research.md`](clinical-elsi-guard/docs/real-world-research.md) for per-source attribution.

## Repository structure

Built for **MLH Global Hack Week: Open Source Week**.

| Path | Contents |
| :--- | :--- |
| [`clinical-elsi-guard/`](clinical-elsi-guard/) | The project: guard, FastMCP server, evaluation, judge console, tests |
| [`brainstorm.md`](brainstorm.md) | Hack week idea log |
| [`.github/workflows/`](.github/workflows/) | CI (live `timescaledb-ha:pg16` tests) and GitHub Pages deploy of the judge console |

Released under the [Apache License 2.0](clinical-elsi-guard/LICENSE).
