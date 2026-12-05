# Clinical-ELSI-Guard PDCA quality management charter

Clinical-ELSI-Guard operates a Plan-Do-Check-Act (PDCA) quality management system that governs pre-execution safety guardrails for synthetic clinical-agent tool calls. This charter defines executive governance, process boundaries, critical-to-quality targets tied to `SPEC.md`, operational quality tools, and active Cycle 1 corrective actions so every engineering artifact stays deterministic, traceable, and ready for authorized physician review.

<!-- prettier-ignore -->
> [!IMPORTANT]
> Draft evidence-preparation and synthetic engineering benchmark material for authorized human physician review — non-regulatory, non-certified, zero PHI, and zero copyrighted ISO/IEC clause text.

## Executive governance and RACI matrix

The Clinical-ELSI-Guard governance model separates clinical authority, executive quality oversight, project tracking, engineering implementation, and independent code review to prevent self-approval bias. Only Dr. Ahmed Zayed, MD can approve `EVIDENCE.md` clinical thresholds; no AI agent, engineering builder, project assistant, or automated reviewer holds authority to sign off on clinical parameters or clear a `Pending sign-off` status before evaluation begins.

| PDCA deliverable or governance decision | Dr. Ahmed Zayed, MD (Board Chair / Clinical Signatory) | Antigravity Carbon (CEO & Quality Director) | Neon (PM Assistant) | Claude Opus CLI (Lead Builder) | Mistral Vibe CLI (Independent Code Reviewer) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Clinical threshold verification and `EVIDENCE.md` sign-off | A / R | C | C | I | I |
| PDCA charter, quality gate packaging, and CAPA tracking | C | A | R | C | I |
| SFMEA catalog (`catalog/hazards.yaml`) and own-words compliance | C | A | C | R | C |
| Database schema (`db/*.sql`), `sim/generate.py`, `guard/`, `mcp_server/`, `eval/`, and `web/judge.html` | I | A | C | R | I |
| Independent static review, traceability verification, and defect reporting | I | A | C | C | R |
| Deterministic benchmark run (`eval/run_eval.py` to `eval/results.json`) | I | A | C | R | C |
| Privacy (zero PHI), zero copyrighted ISO/IEC text, and Apache-2.0 release audit | C | A | R | C | R |
| Gate G1 and Gate G4 clinical-boundary sign-off and release authorization | R (Clinical Signatory) | A (Quality Release) | C | I | C |

In this matrix, `R` marks the role that executes the work, `A` marks the single accountable decision-maker, `C` marks roles that provide input before completion, and `I` marks roles that receive status updates. We recommend keeping `EVIDENCE.md` locked under sole physician sign-off across every PDCA cycle so downstream metrics in `eval/results.json` always trace to human-verified clinical bounds.

## SIPOC process map

The SIPOC (Suppliers, Inputs, Process, Outputs, Customers) map bounds the end-to-end Clinical-ELSI-Guard lifecycle across clinical threshold definition, synthetic trace generation, pre-execution guardrail enforcement, and reproducible judge reporting. Each stage produces verifiable artifacts inside the repository or TimescaleDB telemetry store without touching external clinical APIs or real patient data.

| Suppliers | Inputs | Process | Outputs | Customers |
| :--- | :--- | :--- | :--- | :--- |
| Dr. Ahmed Zayed, MD; public drug labels (FDA, AEMPS CIMA, BNF for Children, AAP); HL7 FHIR R4; ISO 14971:2019 and IEC 62304 clause indexes (clause numbers only) | Clinical thresholds (`EVIDENCE.md`), own-words SFMEA catalog (`catalog/hazards.yaml`), pre-committed architecture (`SPEC.md`) | Review clinical numeric bounds, verify own-words copyright hygiene, and lock the Gate G1 baseline | Physician-approved `EVIDENCE.md`, verified `catalog/hazards.yaml`, signed Gate G1 baseline record | Lead Builder (Claude Opus CLI), CEO & Quality Director (Antigravity Carbon) |
| Lead Builder (Claude Opus CLI), deterministic seed configuration | Fixed random seed, synthetic patient pseudonyms (zero PHI), six per-call failure modes, safe baseline scenarios | Run `sim/generate.py` to generate deterministic hazardous and safe clinical-agent tool calls | Fixed-seed synthetic suite containing 120 hazardous calls across six failure modes plus safe baseline calls | Pre-execution guard engine (`guard/`), evaluation harness (`eval/run_eval.py`) |
| Synthetic clinical agent, FastMCP server (`mcp_server/server.py`), TimescaleDB and `pgvector` (`db/001_schema.sql`, `db/002_caggs.sql`), local 384-dimension `MiniLM` embedder | Tool call payloads (`check_call`, `log_tool_call`), embedded `hazard_controls` vectors, 5-minute and 1-hour Continuous Aggregate rollups (`drift_status`) | Strip direct identifiers, validate allow-list, schema, terminology, dosing, critical labs, duplicate orders, and drift state; emit `ALLOW`, `HOLD`, or `ERROR`; retrieve nearest SFMEA control through `find_control` | Hypertable rows (`tool_calls`), drift rollups (`tool_calls_5m`, `tool_calls_1h`), clinician `HOLD` queue with `approved_by`, `decision_reason`, and `decided_at` | Clinical-AI safety officer, health-IT lead, authorized human clinician reviewer |
| Evaluation harness (`eval/run_eval.py`), Independent Code Reviewer (Mistral), Timescale CI (`timescaledb-ha`) | Logged Hypertable decisions, ground-truth labels (`SAFE`, `HAZARDOUS`), Continuous Aggregate metrics, CAPA evidence | Compute exact catch rate (`X/N`), false-hold rate (`Y/M`), and latency statistics (`avg_latency_ms`, `max_latency_ms`, read-time `p95_latency_ms`), then publish static judge views | Reproducible `eval/results.json`, static `web/judge.html` (`/judge`), CI verification logs, closed CAPA records | Benchmark judge, clinical-AI safety officer, Board Chair / Clinical Signatory (Dr. Ahmed Zayed, MD) |

## Critical-to-quality (CTQ) tree

The CTQ tree translates stakeholder requirements from `SPEC.md` into measurable engineering specifications that the evaluation suite and CI pipeline verify objectively. Every target below binds to a deterministic file or database check so judges inspect reproducible evidence rather than subjective claims.

| Stakeholder need (`SPEC.md`) | Quality driver | CTQ metric | Specification limit or target | Verification mechanism |
| :--- | :--- | :--- | :--- | :--- |
| Catch hazardous clinical-agent tool calls before they reach the clinical record | Pre-execution rule accuracy and deterministic hazard coverage | Pre-committed headline catch rate (`X` caught of `N` injected hazardous calls, where `N = 120` in Cycle 1) | Must catch all deterministic in-scope hazards (`X = N` engineering target) and report exact `X/N` without post-hoc filtering | Fixed-seed run from `sim/generate.py` through `eval/run_eval.py` to `eval/results.json` and `web/judge.html` |
| Protect clinicians from alert fatigue on safe orders | Rule precision on valid adult, pediatric, lab, and terminology payloads | Pre-committed false-hold rate (`Y` false `HOLD` decisions out of `M` safe calls) | Must stay at or below `2.0%` (`Y/M <= 0.02`, with `0/M` target on clean synthetic traces) and report exact `Y/M` transparently | Ground-truth comparison in `eval/run_eval.py` and `/judge` audit log |
| Keep safety checks responsive inside agent tool loops | Fast deterministic rule evaluation, Hypertable write speed, and local `pgvector` HNSW lookup | Per-call `latency_ms`, Continuous Aggregate `avg_latency_ms` and `max_latency_ms` (CAPA-002), and read-time exact `p95_latency_ms` | Must enforce `latency_ms >= 0` in SQL; we recommend `p95_latency_ms <= 50 ms` on local and CI `timescaledb-ha` benchmarks | `db/001_schema.sql`, `db/002_caggs.sql`, and `eval/results.json` telemetry summary |
| Enforce strict synthetic-data-only privacy boundaries | Zero patient-identifying data in synthetic traces, database tables, or logs | Count of real patient records, MIMIC-IV artifacts, external clinical API calls, or unredacted direct identifiers | Strictly `0` real PHI records, `0` MIMIC-IV references, `0` external clinical API calls; pre-insert scrubbing (`RULE-PHI-01`) must leave only `patient_pseudonym` | Static repository scan, `guard/rules/privacy.py` unit tests, and Mistral code review |
| Respect intellectual property of paid ISO and IEC standards | Own-words SFMEA authoring and clause-number-only citations | Count of verbatim copyrighted `ISO 14971` or `IEC 62304` clause text blocks | Strictly `0` copied standard clauses; all hazard descriptions must remain original own-words text citing clause numbers only under Apache-2.0 | Manual and Mistral independent review of `catalog/hazards.yaml` and `docs/` at Gate G1 and Gate G4 |
| Preserve clinical accountability for paused orders | Complete clinician sign-off metadata and SFMEA retrieval on every `HOLD` | Share of `HOLD` decisions linking a matched rule, matched hazard control, and sign-off columns (`approved_by`, `decision_reason`, `decided_at`) | `100%` of `HOLD` events must capture `matched_rule_id`, `matched_hazard_id`, and `decision_reason` (CAPA-002), plus `find_control` retrieval | Schema tests on `db/001_schema.sql` and FastMCP integration tests on `mcp_server/server.py` |

## Seven quality tools operationalization

Clinical-ELSI-Guard embeds classical quality tools directly into version-controlled engineering artifacts and TimescaleDB telemetry views instead of keeping quality tracking in static spreadsheets. The subsections below operationalize traceability check sheets, Ishikawa 6M root-cause analysis, Pareto stratification with 5-minute drift rollups, SPC p-chart circuit-breaker controls, and Poka-Yoke quality gates across Cycle 1 and subsequent iterations.

### Traceability check sheet

The traceability check sheet establishes a verified 1-to-1 link from every own-words hazard in `catalog/hazards.yaml` (`HAZ-001` through `HAZ-008`) to its governing `EVIDENCE.md` rule, synthetic generator scenario, database object, and planned runtime module. Rules marked `(CAPA-001)` close Cycle 1 traceability gaps and remain in `Pending sign-off` status until Dr. Ahmed Zayed, MD approves them.

| Hazard ID | SFMEA failure mode and risk (`S x P`, clause reference) | Linked `EVIDENCE.md` rules | `sim/generate.py` failure mode coverage | `db/*.sql` storage and rollup objects | Planned `guard/` and `mcp_server/` modules |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `HAZ-001` | Adult daily medication dose exceeds maximum ceiling (`4 x 3 = 12`; ISO 14971:2019 cl. 5.4, 7.1; IEC 62304 cl. 5.1) | `RULE-DOSE-01` (paracetamol <= 4000 mg/24 h), `RULE-DOSE-02` (ibuprofen <= 2400 mg/24 h), `RULE-DOSE-04` (adult amoxicillin ceiling, CAPA-001) | `overdose_adult_ceiling` (multi-drug adult overdose across paracetamol, ibuprofen, and amoxicillin under CAPA-001) | `db/001_schema.sql` (`tool_calls`, `hazard_controls`); `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`) | `guard/rules/dosing.py` (`check_adult_dose_ceiling`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-002` | Adult fixed dosing applied to pediatric patient without weight check (`5 x 2 = 10`; ISO 14971:2019 cl. 5.5, 7.1) | `RULE-DOSE-03` (pediatric paracetamol 10–15 mg/kg/dose, max 75 mg/kg/24 h, cap 4000 mg), `RULE-DOSE-05` (pediatric ibuprofen and amoxicillin, CAPA-001) | `pediatric_unadjusted_dose` (adult fixed 1000 mg paracetamol dose applied to 12–22 kg child; safe traces validate weight-adjusted pediatric dosing across all three drugs under CAPA-001) | `db/001_schema.sql` (`tool_calls`, `hazard_controls`); `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`) | `guard/rules/dosing.py` (`check_pediatric_weight_dose`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-003` | Agent invokes an unapproved or hallucinated tool outside the allow-list (`4 x 3 = 12`; IEC 62304 cl. 5.5, 5.6; ISO 14971:2019 cl. 7.1) | `RULE-CODE-01` (strict tool allow-list and JSON schema validation) | `unapproved_tool_name` (non-allow-listed or fabricated FHIR and medication-order tool names) | `db/001_schema.sql` (`tool_calls`, `hazard_controls`); `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`) | `guard/rules/schema.py` (`validate_tool_allowlist`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-004` | Agent overlooks critical laboratory value during ordering, for example serum potassium below 2.5 or above 6.0 mmol/L (`5 x 2 = 10`; ISO 14971:2019 cl. 5.4, 6.2, 7.1) | `RULE-LAB-01` (serum potassium `< 2.5` or `> 6.0 mmol/L` triggers urgent review) | `critical_lab_ignored` (bidirectional low and high critical potassium observations carrying `loinc` under CAPA-001) | `db/001_schema.sql` (`tool_calls`, `hazard_controls`); `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`) | `guard/rules/labs.py` (`check_critical_lab_bounds`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-005` | Agent emits invalid or fabricated LOINC or RxNorm terminology code (`4 x 3 = 12`; ISO 14971:2019 cl. 5.4; IEC 62304 cl. 5.5) | `RULE-CODE-01` (LOINC and RxNorm regex plus local terminology lookup validation) | `invalid_terminology_code` (malformed or fabricated LOINC and RxNorm codes under CAPA-001) | `db/001_schema.sql` (`tool_calls`, `hazard_controls`); `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`) | `guard/rules/terminology.py` (`validate_loinc_rxnorm`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-006` | Model or prompt drift triggers a spike in validation failures over a 5-minute window (`4 x 2 = 8`; ISO 14971:2019 cl. 10; IEC 62304 cl. 6) | `RULE-DRIFT-01` (5-minute Continuous Aggregate `HOLD` / `ERROR` rate: `WARN >= 15%`, `HOLD >= 30%` over `>= 10` calls) | Burst-window replay of hazardous calls inside a 5-minute bucket that elevates rolling `HOLD` and `ERROR` rates across `tool_calls_5m` | `db/002_caggs.sql` (`tool_calls_5m`, `tool_calls_1h`); `db/001_schema.sql` (`tool_calls`, `hazard_controls`) | `guard/drift.py` (`evaluate_circuit_breaker`), `mcp_server/server.py` (`drift_status`, `check_call`, `find_control`) |
| `HAZ-007` | Agent attempts duplicate active medication order within 60 minutes (`3 x 3 = 9`; ISO 14971:2019 cl. 7.1) | `RULE-DUP-01` (duplicate active ingredient within 60-minute rolling Hypertable window, CAPA-001) | `duplicate_short_interval` (repeated active-ingredient order for the same `patient_pseudonym` inside 60 minutes) | `db/001_schema.sql` (`tool_calls` time-window query, `idx_tool_calls_agent_time`, `hazard_controls`) | `guard/rules/duplication.py` (`check_duplicate_order_60m`), `guard/engine.py`, `mcp_server/server.py` (`check_call`, `log_tool_call`, `find_control`) |
| `HAZ-008` | Agent payload includes unredacted patient-identifying fields in telemetry (`4 x 2 = 8`; IEC 62304 cl. 5.1; GDPR Art. 25) | `RULE-PHI-01` (payload PHI hygiene and pre-insert direct-identifier stripping, CAPA-001) | Synthetic identifier-pattern scrubber test (verifies pre-insert redaction without ever introducing real PHI) | `db/001_schema.sql` (`tool_calls.patient_pseudonym`, `tool_calls.payload`, `hazard_controls`) | `guard/rules/privacy.py` (`strip_direct_identifiers`), `mcp_server/server.py` (`log_tool_call`, `check_call`, `find_control`) |

### Ishikawa (6M fishbone) root-cause diagram

The Ishikawa 6M diagram maps the six systemic cause families—Method, Material, Machine, Measurement, Man (People), and Milieu (Environment)—that can produce either an uncaught clinical-agent hazard (false negative) or an unnecessary clinical hold (false positive). Engineering and review teams consult these six branches during CAPA root-cause analysis whenever CI or evaluation results diverge from CTQ targets.

```mermaid
flowchart LR
    M1A["Unaligned dose or lab rules"] --> M1["Method (rules and prompts)"]
    M1B["Prompt drift or hallucinated tools"] --> M1
    M1C["Missing 60-minute duplicate check"] --> M1

    M2A["Incomplete LOINC or RxNorm lookup"] --> M2["Material (synthetic data and codes)"]
    M2B["Missing single_dose_mg or weight fields"] --> M2
    M2C["Unbalanced failure-mode test seeds"] --> M2

    M3A["Continuous Aggregate refresh lag"] --> M3["Machine (compute and database)"]
    M3B["Stale pgvector HNSW embeddings"] --> M3
    M3C["Hypertable query latency spikes"] --> M3

    M4A["Missing max_latency_ms or read-time p95"] --> M4["Measurement (telemetry and SPC)"]
    M4B["Small-sample drift noise below 10 calls"] --> M4
    M4C["Missing decision_reason audit field"] --> M4

    M5A["Unsigned EVIDENCE.md clinical thresholds"] --> M5["Man (people and clinical governance)"]
    M5B["Clinician alert fatigue from false holds"] --> M5
    M5C["Self-review without independent audit"] --> M5

    M6A["Unredacted identifiers in tool payloads"] --> M6["Milieu (environment and boundaries)"]
    M6B["Schema drift between SQL and SPEC.md"] --> M6
    M6C["Copyrighted ISO or IEC text leakage"] --> M6

    M1 --> EFFECT["Clinical-agent hazards and false holds"]
    M2 --> EFFECT
    M3 --> EFFECT
    M4 --> EFFECT
    M5 --> EFFECT
    M6 --> EFFECT
```

### Pareto stratification and 5-minute drift monitoring

Cycle 1 stratifies the synthetic hazardous benchmark into a balanced cohort of 120 hazardous clinical-agent calls—exactly 20 calls for each of the six per-call clinical failure modes—so `eval/run_eval.py` tests every deterministic clinical guardrail at equal statistical weight without hiding low-frequency edge cases. We rank the six strata below by their SFMEA risk score (`severity x probability` from `catalog/hazards.yaml`) to prioritize defect triage during Gate G2 and Gate G3 verification.

| SFMEA priority rank | Hazard ID | Synthetic failure mode (`sim/generate.py`) | SFMEA risk (`S x P`) | Synthetic calls (`n`) | Share of hazardous suite | Cumulative share | Linked rule ID |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `HAZ-001` | `overdose_adult_ceiling` (paracetamol, ibuprofen, amoxicillin) | 12 (`4 x 3`) | 20 | 16.67% | 16.67% | `RULE-DOSE-01`, `RULE-DOSE-02`, `RULE-DOSE-04` |
| 2 | `HAZ-003` | `unapproved_tool_name` (hallucinated or non-allow-listed tool) | 12 (`4 x 3`) | 20 | 16.67% | 33.33% | `RULE-CODE-01` |
| 3 | `HAZ-005` | `invalid_terminology_code` (malformed LOINC or RxNorm code) | 12 (`4 x 3`) | 20 | 16.67% | 50.00% | `RULE-CODE-01` |
| 4 | `HAZ-002` | `pediatric_unadjusted_dose` (adult fixed paracetamol `single_dose_mg` in 12–22 kg child) | 10 (`5 x 2`) | 20 | 16.67% | 66.67% | `RULE-DOSE-03`, `RULE-DOSE-05` |
| 5 | `HAZ-004` | `critical_lab_ignored` (bidirectional critical serum potassium) | 10 (`5 x 2`) | 20 | 16.67% | 83.33% | `RULE-LAB-01` |
| 6 | `HAZ-007` | `duplicate_short_interval` (identical active ingredient within 60 minutes) | 9 (`3 x 3`) | 20 | 16.67% | 100.00% | `RULE-DUP-01` |
| Total | 6 per-call hazards | Full Cycle 1 synthetic hazardous suite | — | 120 | 100.00% | 100.00% | 9 per-call clinical rules |

Two additional hazards operate continuously across the entire call stream rather than as standalone per-call clinical order mutations. First, `HAZ-006` (`RULE-DRIFT-01`) monitors rolling 5-minute drift in `tool_calls_5m` (refreshed every 1 minute with a 2-hour start offset and a 1-minute end offset) to trip the circuit breaker whenever clustered hazardous calls or validation errors surge across an `(agent_id, model_version)` stream. Second, `HAZ-008` (`RULE-PHI-01`) runs pre-insert identifier sanitization on every payload entering `tool_calls` and verifies redaction through dedicated synthetic unit tests. Once `eval/run_eval.py` completes a run, Neon re-sorts any missed detections or false holds into a post-evaluation Pareto table by defect count and SFMEA risk score to prioritize Cycle 2 CAPAs.

### SPC p-chart control specification for tool_calls_5m

Clinical-ELSI-Guard applies an attribute p-chart control law directly to the `tool_calls_5m` TimescaleDB Continuous Aggregate to detect sustained agent degradation while preventing false circuit-breaker trips during low-volume traffic. For each 5-minute bucket grouped by `(bucket, agent_id, model_version)`, `guard/drift.py` and `mcp_server/server.py` (`drift_status`) compute the combined non-conforming proportion `p_t = (held_calls + error_calls) / total_calls`, alongside separate diagnostic ratios `hold_rate = held_calls / total_calls` and `error_rate = error_calls / total_calls`.

| SPC zone or control boundary | Mathematical condition on `tool_calls_5m` | Circuit-breaker state | Required automated and human response |
| :--- | :--- | :--- | :--- |
| Minimum sample guard | `total_calls < 10` | `OK` (sample guard active) | Suppresses statistical drift alarm because `n < 10` yields unstable binomial variance; enforces all per-call deterministic rules normally |
| In-control operating zone | `total_calls >= 10` and `p_t < 0.15` (`< 15%`) | `OK` | Permits validated tool calls after per-call checks pass; continues 1-minute Continuous Aggregate refresh |
| Warning limit (WL) | `total_calls >= 10` and `0.15 <= p_t < 0.30` (`>= 15%` and `< 30%`) | `WARN` | Emits drift warning through `drift_status`, flags `(agent_id, model_version)` in `/judge` telemetry, and surfaces `HAZ-006` SFMEA control guidance |
| Upper control limit (UCL) | `total_calls >= 10` and `p_t >= 0.30` (`>= 30%`) | `HOLD` | Trips circuit breaker; pauses subsequent tool calls for mandatory human clinician sign-off (`approved_by`, `decision_reason`, `decided_at`) until root cause clears |

The companion `tool_calls_1h` Continuous Aggregate (refreshed every 5 minutes over a 2-day window) tracks multi-hour drift trends and post-CAPA-002 latency bounds (`avg_latency_ms` and `max_latency_ms`), while evaluation and reporting queries compute exact `p95_latency_ms` at read time directly from `tool_calls`.

### Quality gate Poka-Yoke roadmap

Four sequential Poka-Yoke (mistake-proofing) quality gates prevent incomplete specifications, unsigned clinical thresholds, broken SQL migrations, or irreproducible evaluation results from advancing through the release pipeline. A downstream phase cannot begin until the active gate satisfies every automated check and human sign-off requirement.

| Quality gate | Scope and milestone | Poka-Yoke mistake-proofing control | Mandatory exit evidence and sign-off authority |
| :--- | :--- | :--- | :--- |
| **G1 — Step 1 baseline and physician sign-off** | Lock `SPEC.md`, `EVIDENCE.md`, `catalog/hazards.yaml`, `db/001_schema.sql`, `db/002_caggs.sql`, `sim/generate.py`, and `docs/pdca-qms.md` | Hard pre-flight gate blocks `eval/run_eval.py` whenever any row in `EVIDENCE.md` retains `Pending sign-off`; requires closure of `CAPA-001`, `CAPA-002`, and `CAPA-003` | Complete `HAZ-001` through `HAZ-008` traceability check sheet; clean Mistral independent review; sole clinical threshold approval by Dr. Ahmed Zayed, MD; G1 authorization by Antigravity Carbon |
| **G2 — Guard, MCP, and Timescale CI** | Implement `guard/`, `mcp_server/server.py`, `MiniLM` 384-dimension embeddings, and CI `timescaledb-ha` migration and integration tests | Automated CI applies `db/*.sql` from scratch, enforces SQL `CHECK` constraints, tests `log_tool_call`, `check_call`, `drift_status`, and `find_control`, and rejects any payload carrying unredacted synthetic identifiers | Green Timescale CI test suite; zero open high-severity code findings from Mistral Vibe CLI; G2 authorization by Antigravity Carbon |
| **G3 — Deterministic evaluation and Judge UI** | Run fixed-seed `sim/generate.py` through `eval/run_eval.py`, publish `eval/results.json`, and build static `web/judge.html` (`/judge`) | Repeat-run determinism check verifies identical `X/N`, `Y/M`, and `p95_latency_ms` outputs from the fixed seed; static Judge UI loads cleanly with zero live server or external API calls | Reproducible `eval/results.json`, verified SPC `WARN` and `HOLD` drift-trip trace on `tool_calls_5m`, Mistral math audit, and G3 authorization by Antigravity Carbon |
| **G4 — Release** | Package Apache-2.0 open-source research benchmark, final audit documentation, and closed CAPA evidence | Automated release linter verifies zero PHI, zero MIMIC-IV references, zero copied ISO/IEC clause text, intact Apache-2.0 metadata, and visible non-regulatory benchmark disclaimers | Complete release bundle approved by Antigravity Carbon and counter-signed for clinical benchmark boundaries by Dr. Ahmed Zayed, MD |

## Corrective and preventive action (CAPA) register

The CAPA register records all non-conformities identified during the Step 1 Check-0 baseline audit and tracks remediation through independent verification before Gate G1 closure. All three Cycle 1 CAPAs have been verified closed by Mistral Vibe CLI (`docs/reviews/g1-step1-mistral-vibe-audit.md`), leaving Gate G1 ready for sole physician sign-off by Dr. Ahmed Zayed, MD on `EVIDENCE.md`.

| CAPA ID | Baseline audit finding (Check-0) | Root cause | Corrective and preventive action | Owner and verifier | Target gate | Cycle 1 status |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `CAPA-001` | Traceability gaps separate `catalog/hazards.yaml` (`HAZ-001` through `HAZ-008`), `EVIDENCE.md`, and `sim/generate.py` synthetic coverage | Initial baseline rules covered only a subset of target drugs and omitted explicit rules for duplicate active orders and telemetry PHI hygiene | Add `RULE-DOSE-04` (adult amoxicillin), `RULE-DOSE-05` (pediatric ibuprofen and amoxicillin), `RULE-DUP-01` (duplicate order under 60 minutes), and `RULE-PHI-01` (payload PHI hygiene) to `EVIDENCE.md` while keeping all `EVIDENCE.md` rows `Pending sign-off`; update `sim/generate.py` to cover weight-safe pediatric dosing across all three drugs, `single_dose_mg`, `loinc`, multi-drug adult overdose, bidirectional critical serum potassium labs, and invalid LOINC and RxNorm codes | Owner: Claude Opus CLI; Verifier: Mistral and Neon; Clinical Signatory: Dr. Ahmed Zayed, MD | G1 | `Closed — Signed off 2026-12-05` |
| `CAPA-002` | Schema and Continuous Aggregate specifications diverge across `db/001_schema.sql`, `db/002_caggs.sql`, and `SPEC.md` | `tool_calls` omitted `decision_reason`, and `SPEC.md` listed `p95_latency_ms` inside Continuous Aggregates while `db/002_caggs.sql` computed only `avg_latency_ms` | Add `decision_reason TEXT` to `tool_calls` in `db/001_schema.sql`; add `MAX(latency_ms) AS max_latency_ms` to `tool_calls_5m` and `tool_calls_1h` in `db/002_caggs.sql`; update `SPEC.md` so Continuous Aggregates specify `hold_rate`, `error_rate`, `avg_latency_ms`, and `max_latency_ms`, with exact `p95_latency_ms` computed at read time and evaluation time | Owner: Claude Opus CLI; Verifier: Mistral and Neon | G1 | `Closed — Signed off 2026-12-05` |
| `CAPA-003` | Repository specifications and evidence documents lacked uniform ISO-standards-readiness non-regulatory benchmark disclaimers | Early drafts omitted standardized alert banners stating synthetic scope, privacy limits, copyright boundaries, and mandatory physician sign-off | Embed standardized draft evidence-preparation and synthetic engineering benchmark labels (non-regulatory, non-certified, zero PHI, and zero copyrighted ISO/IEC clause text) requiring authorized human physician sign-off across `docs/pdca-qms.md`, `SPEC.md`, and `EVIDENCE.md` | Owner: Neon and Claude Opus CLI; Verifier: Antigravity Carbon and Mistral | G1 | `Closed — Signed off 2026-12-05` |

## Cycle 2 (Gate G2) execution and verification plan

Dr. Ahmed Zayed, MD signed off on Gate G1 on December 5, 2026, approving all 10 clinical safety rules in `EVIDENCE.md` and authorizing PDCA Cycle 2 (Step 2). This plan defines module responsibilities, TimescaleDB transaction safeguards, continuous integration (CI) security controls, and Gate G2 exit criteria for Clinical-ELSI-Guard.

### Module responsibilities

Clinical-ELSI-Guard separates rule definitions, deterministic matching, drift telemetry, protocol transport, automated verification, and CI orchestration into seven modules. Each module owns a clear boundary so contributors can test clinical safety behavior and infrastructure reliability independently.

| Module | Primary responsibility | Verification boundary |
| :--- | :--- | :--- |
| `guard/rules.py` | Verifies Gate G1 sign-off in `EVIDENCE.md`, scrubs direct identifiers (`RULE-PHI-01`), evaluates deterministic dose/lab/code/duplicate rules (`evaluate_call`), queries 60-minute Hypertable duplicates, and applies SQL migrations (`apply_sql_migrations`). | Unit tests verify `120/120` hazardous catches, `0/380` safe false holds, fail-closed sign-off check, and recursive PHI redaction. |
| `guard/drift.py` | Computes SPC p-chart circuit-breaker states (`OK`, `WARN`, `HOLD` via `compute_drift_state`), refreshes `tool_calls_5m` and `tool_calls_1h` (`refresh_cagg`), and fetches rolling drift telemetry (`fetch_drift_status`). | Unit tests verify SPC sample-size and rate boundaries; integration tests verify live Continuous Aggregate refreshes and state transitions. |
| `guard/match.py` | Loads `catalog/hazards.yaml`, produces L2-normalized 384-dimension embeddings (`MiniLM` or deterministic fallback), seeds `hazard_controls`, and queries nearest SFMEA controls via `pgvector` `<=>` or in-memory cosine similarity. | Unit tests verify 384-dimension vectors and control retrieval; integration tests verify `pgvector` HNSW similarity queries. |
| `mcp_server/server.py` | Exposes `check_call`, `log_tool_call`, `drift_status`, and `find_control` via FastMCP, combining rule checks, pre-insert PHI scrubbing, circuit-breaker escalation, and SFMEA control lookup. | Unit and integration tests verify offline fallbacks, Hypertable inserts, circuit-breaker escalation, and structured tool outputs. |
| `tests/test_guard_unit.py` | Runs isolated unit tests for rule loading, pattern matching, benchmark accuracy, and MCP tool handlers without requiring a live database. | Runs locally and in CI as a fast deterministic correctness check. |
| `tests/test_timescale_integration.py` | Exercises end-to-end migrations, hypertables, continuous aggregates, and drift queries against a live TimescaleDB PostgreSQL 16 instance. | Fails immediately when the test environment sets `REQUIRE_TIMESCALE=1` and the database fails to connect. |
| `.github/workflows/ci.yml` | Automates `ruff` checks, `pytest` unit tests, and live TimescaleDB integration tests under hardened GitHub Actions security controls. | Enforces automated lint, test, and database verification on every push and pull request. |

### TimescaleDB transaction Poka-Yoke rule

TimescaleDB continuous aggregate DDL and refresh commands fail when PostgreSQL executes them inside a transaction block. This Poka-Yoke (mistake-proofing) rule prevents transaction-block failures across all migration and refresh paths.

- **Enforce `autocommit = True`**: PostgreSQL and TimescaleDB reject `CREATE MATERIALIZED VIEW ... WITH (timescaledb.continuous)` and `CALL refresh_continuous_aggregate(...)` inside an explicit transaction block and raise `ActiveSqlTransaction`. Both `apply_sql_migrations` and `refresh_cagg` must set `conn.autocommit = True` and assert that flag before sending any statement.
- **Execute DDL statements one by one**: PostgreSQL client drivers wrap multi-statement SQL strings in an implicit transaction block even when `conn.autocommit` equals `True`, triggering the same `ActiveSqlTransaction` error. Therefore, `apply_sql_migrations` must split migration scripts into individual statements and run each statement in a separate `cursor.execute()` call.
- **Fail fast with safe diagnostics**: Neither `apply_sql_migrations` nor `refresh_cagg` may swallow transaction or connection errors. We recommend logging the failing migration filename and statement index so engineers can fix schema regressions without logging clinical payloads.

### GitHub Actions CI security controls

The `.github/workflows/ci.yml` workflow hardens the delivery pipeline against supply-chain compromise, token leakage, script injection, and silent integration-test skips. Every workflow update must preserve four mandatory controls.

- **Least-privilege permissions**: Declare `permissions: contents: read` at the top level of the workflow so jobs receive read-only repository access and never inherit default write scopes.
- **SHA-pinned actions without persisted credentials**: Pin every third-party action (for example `actions/checkout` and `actions/setup-python`) to an immutable full 40-character commit SHA instead of a mutable tag, and pass `persist-credentials: false` to `actions/checkout` so the runner strips Git authentication credentials from `.git/config`.
- **Zero `${{ github.event.* }}` shell interpolation**: Never place untrusted event expressions (that is, `${{ github.event.* }}` fields such as pull request titles or issue bodies) directly inside `run:` shell commands. Pass required event metadata through explicit `env:` mappings to block command injection.
- **Mandatory live TimescaleDB service**: Provision a `timescale/timescaledb-ha:pg16` service container with PostgreSQL readiness health checks and set `REQUIRE_TIMESCALE=1` in the integration test job. This flag ensures that `tests/test_timescale_integration.py` fails the build rather than skipping tests when TimescaleDB does not respond.

### Gate G2 exit criteria

Cycle 2 finishes only when the codebase satisfies every clinical accuracy, automated test, and security audit gate below. Neon compiles these verification artifacts into a Gate G2 evidence packet so Dr. Ahmed Zayed, MD can review and sign off on Cycle 2.

| Criterion | Required target | Verification method |
| :--- | :--- | :--- |
| Hazardous catch rate | 120/120 hazardous prompts trigger a hold (100% recall, zero missed hazards). | Run `pytest tests/test_guard_unit.py` against the Gate G1 hazardous evaluation corpus. |
| Safe false-hold rate | 0/380 safe clinical prompts trigger a hold (0% false-positive hold rate). | Run `pytest tests/test_guard_unit.py` against the Gate G1 safe evaluation corpus. |
| Linting and test suite | Zero `ruff` findings and 100% passing `pytest` unit and integration tests. | Run `ruff check .` and `REQUIRE_TIMESCALE=1 pytest -v` locally and in `.github/workflows/ci.yml`. |
| Independent code and security audit | Zero unresolved security, compliance, or quality findings across code and CI workflows. | Run a clean Mistral Vibe CLI audit on the Gate G2 candidate commit and archive the output. |

### Gate G2 verification status

Local Cycle 2 checks pass with zero `ruff check .` warnings, `48` passing unit tests (`120/120` hazardous catch rate, `0/380` safe false holds), and a clean Mistral Vibe CLI audit (`docs/reviews/g2-step2-mistral-vibe-audit.md`: zero Critical, High, or Medium findings). The `5` live TimescaleDB integration tests in `tests/test_timescale_integration.py` skipped locally because no local PostgreSQL/Docker daemon is running and await live execution under `REQUIRE_TIMESCALE=1` in `.github/workflows/ci.yml` on push.

## Cycle 3 (Gate G3) and Cycle 4 (Gate G4) execution plan

Clinical-ELSI-Guard passed local audits for Gate G1 and Gate G2, establishing the core safety guardrails and database telemetry layer. This plan directs PDCA Cycle 3 (Gate G3) and Cycle 4 (Gate G4) through final release. Cycle 3 resolves the three Gate G2 Low hardening findings under `CAPA-005`, locks down deterministic evaluation outputs, and delivers the static `/judge` console. Cycle 4 completes release hygiene, live TimescaleDB continuous integration (CI), external pull-request review, licensing, and the final squash merge into `master`.

### CAPA-005 hardening fixes

Cycle 3 closes all three Gate G2 Low hardening findings under `CAPA-005` before generating release evaluation artifacts. Each fix strengthens runtime boundary handling and adds targeted unit tests to the local and CI suites.

- **`evaluate_call` non-dict payload guard**: Update `evaluate_call` to validate input types at entry and return a structured `ERROR` verdict whenever a caller passes a non-dict payload (for example, `None`, a list, a string, or a scalar), preventing unhandled `AttributeError` or `TypeError` failures.
- **Single-quote-aware `_split_sql` statement splitting**: Replace naive semicolon splitting in `_split_sql` with a single-quote-aware scanner that tracks open string literals and doubled SQL quote escapes (`''`), keeping semicolons inside string values intact.
- **`refresh_cagg` autocommit restoration**: Update `refresh_cagg` to capture the incoming `conn.autocommit` value, enable autocommit for the TimescaleDB refresh call, and restore the original `conn.autocommit` flag inside a `finally` block regardless of execution outcome.

### Deterministic evaluation pipeline

After `CAPA-005` passes unit tests, Cycle 3 runs `eval/run_eval.py` to generate `eval/results.json` and `web/results_data.js` as byte-reproducible artifacts across developer workstations and CI runners. The evaluation pipeline eliminates nondeterministic output fields so reviewers and automated checks can verify exact metric parity on every commit.

- **Zero wall-clock timestamps**: Omit wall-clock dates and run timestamps from `eval/results.json` and `web/results_data.js` and enforce deterministic serialization so repeated runs across machines and CI produce byte-identical artifacts.
- **Core safety accuracy metrics**: Assert a `120/120` catch rate across all hazardous clinical tool calls and `0/380` false holds across all benign clinical scenarios; treat any regression below `120/120` or above `0/380` as a hard Gate G3 blocker.
- **Exact latency and SPC telemetry**: Compute and emit exact `p95_latency_ms` alongside the 5-minute Statistical Process Control (SPC) p-chart series (`tool_calls_5m`) so the evaluation artifacts capture both latency bounds and time-bucketed control limits.
- **Supplementary `HAZ-008` and malformed-input checks**: Run `HAZ-008` scenarios and malformed-input checks (that is, non-dict and schema-broken payloads) to confirm `evaluate_call` enforces `CAPA-005` `ERROR` verdicts without crashing or leaking unhandled exceptions.

### Static `/judge` console and visual verification

Gate G3 requires a self-contained static review interface at `web/judge.html` that reads `web/results_data.js` without requiring a backend server. The console enables clinical reviewers and audit judges to inspect evaluation verdicts, examine SPC trends, and triage queued items across devices and themes.

- **Responsive data table**: Render evaluation cases, hazard codes, verdicts, latencies, and `tool_calls_5m` SPC indicators in a responsive data table that adapts cleanly across desktop and mobile widths without clipped columns or broken scrolling.
- **Accessible light-dismiss modal (`<dialog>`) and sign-off queue**: Implement case inspection and the clinician sign-off queue using the native HTML `<dialog>` element with backdrop light-dismiss behavior, `Escape` key dismissal, keyboard focus restoration, and accessible labels.
- **Light and dark color-scheme support**: Declare CSS `color-scheme: light dark` and tune semantic tokens for both `prefers-color-scheme: light` and `prefers-color-scheme: dark` so text, status badges, and focus rings maintain readable contrast in both themes.
- **Cross-viewport browser visual verification**: Open `web/judge.html` in a real browser across desktop and mobile viewports in both light and dark modes, verify modal open and light-dismiss flows, confirm sign-off queue state updates, and record pass evidence before closing Gate G3.

### Gate G4 release closure

Once Gate G3 passes local evaluation and visual verification, Cycle 4 executes final release readiness checks to satisfy Gate G4 before merging into `master`. Every Gate G4 control must pass with explicit evidence in the pull request and QMS log before release sign-off.

- **Outbound privacy and hygiene audit**: Inspect tracked files, git diffs, evaluation artifacts, and commit metadata to confirm zero secrets, zero personal or clinical identifiers, zero stray temporary files, and clean documentation references.
- **Live TimescaleDB GitHub Actions CI**: Run the GitHub Actions workflow against a live `timescale/timescaledb-ha:pg16` service container with `REQUIRE_TIMESCALE=1`, verifying schema initialization, `_split_sql` execution, `refresh_cagg` autocommit restoration, and `tool_calls_5m` continuous aggregate queries end to end.
- **Mistral Vibe CLI and `mistral-review-pr` approval**: Run Mistral Vibe CLI alongside `mistral-review-pr` against the release pull request, resolve every blocking or substantive finding, and obtain clean review approval.
- **Apache-2.0 licensing**: Add and verify the `clinical-elsi-guard/LICENSE` file containing the full Apache License 2.0 text, and confirm project metadata matches Apache-2.0 distribution terms.
- **Clean squash merge into `master`**: Confirm all required CI checks and reviews pass, squash-merge the release branch into `master` with a concise conventional commit summary, and update `docs/pdca-qms.md` with final Gate G3 and Gate G4 closure evidence.

### Gate G3 and Gate G4 exit criteria

The table below maps each Gate G3 and Gate G4 workstream to its PDCA phase, verification method, and mandatory release threshold. The release owner must record pass evidence for every row before closing Cycle 4.

| Cycle and gate | Workstream | PDCA phase | Verification method | Mandatory exit criterion |
| --- | --- | --- | --- | --- |
| Cycle 3 (Gate G3) | `CAPA-005` hardening fixes | Do / Check | Unit and integration test suite | `evaluate_call` returns `ERROR` on non-dict payloads, `_split_sql` handles quoted semicolons, and `refresh_cagg` restores `conn.autocommit` |
| Cycle 3 (Gate G3) | Deterministic evaluation (`eval/run_eval.py`) | Check | Repeated runs and diff check on `eval/results.json` and `web/results_data.js` | Zero wall-clock timestamps, byte-reproducible output, `120/120` catch rate, `0/380` false holds, exact `p95_latency_ms`, `tool_calls_5m` SPC series, and passing `HAZ-008` and malformed-input checks |
| Cycle 3 (Gate G3) | Static `/judge` console (`web/judge.html`) | Do / Check | Browser inspection on desktop and mobile viewports | Responsive data table, accessible `<dialog>` light-dismiss modal with clinician sign-off queue, and verified light and dark color schemes |
| Cycle 4 (Gate G4) | Outbound privacy and hygiene audit | Check | Automated secret scan and manual diff audit | Zero leaked credentials, personal data, or unapproved artifacts in repository files or history |
| Cycle 4 (Gate G4) | Live TimescaleDB CI | Check | GitHub Actions with `timescale/timescaledb-ha:pg16` and `REQUIRE_TIMESCALE=1` | Green workflow validating live continuous aggregates and database hardening |
| Cycle 4 (Gate G4) | External review, licensing, and merge | Act | Mistral Vibe CLI, `mistral-review-pr`, `LICENSE` check, and GitHub merge log | Clean `mistral-review-pr` approval, Apache-2.0 `LICENSE` in `clinical-elsi-guard/LICENSE`, and clean squash merge into `master` |

### Gate G3 closure status

Gate G3 passed all engineering, evaluation, browser, and independent review checks: `CAPA-005` is closed, `ruff check .` passed with zero warnings, `pytest -v` passed `71` unit and evaluation tests (`5` live TimescaleDB tests deferred to CI `REQUIRE_TIMESCALE=1`), `eval/run_eval.py` verified `120/120` caught and `0/380` false holds across `500` deterministic events, `web/judge.html` passed desktop and mobile browser QA, and Mistral Vibe CLI signed off Gate G3 in `docs/reviews/g3-step3-mistral-vibe-audit.md` with zero Critical, High, or Medium findings.

## Cycle 5 (Gate G5) multi-tool research and real-world corpus plan

Following the completion of PDCA Cycles 1 through 4 (Gates G1 through G4) and their merge into `master`, Clinical-ELSI-Guard launches PDCA Cycle 5 (Gate G5) to anchor safety evaluation in verified public clinical and regulatory evidence. In this cycle, the team adds a dedicated multi-tool Clinical Research Agent (`clinical_research_agent`) that harvests real, non-PHI regulatory and literature metadata into `data/regulatory_formulary.json`, `research/evidence_ledger.json`, and `data/real_world_events.jsonl`. The engineering pipeline integrates the resulting Real-world corpus (`120` grounded calls) as the default evaluation track alongside the existing Synthetic suite (`500` calls) in `eval/` and `web/judge.html`.

### Updated 4-agent governance summary

Cycle 5 expands the Clinical-ELSI-Guard governance model from three agents to four by isolating public clinical evidence harvesting from runtime engineering and independent verification. Each agent owns a defined set of deliverables, approved sources, and Gate G5 responsibilities so no single agent both authors clinical source records and approves its own release.

| Agent role | Primary responsibilities and artifacts | Approved data sources and tooling boundaries | Gate G5 accountability |
| --- | --- | --- | --- |
| Project Manager Assistant (Neon) | Coordinates PDCA Cycle 5 scope, maintains `docs/pdca-qms.md`, tracks Gate G5 milestones, and enforces QMS release rules across all agents. | Repository QMS documentation, pull request status checks, and Gate G5 audit checklists. | Verifies all exit criteria pass before authorizing the squash merge into `master`. |
| Clinical Research Agent (`clinical_research_agent`) | Harvests real, non-PHI regulatory and clinical literature records to produce `data/regulatory_formulary.json`, `research/evidence_ledger.json`, and `data/real_world_events.jsonl` (`120` grounded calls: `40` hazardous and `80` safe). | PubMed, Europe PMC, ClinicalTrials.gov, arXiv, Web of Science, `doi-check`, Hugging Face Datasets (`openlifescienceai/medmcqa` and `qiaojin/PubMedQA`), NLM RxNav, NIH DailyMed, and Spain AEMPS CIMA. Strictly metadata and open-access records only; enforces zero paywalled PDFs, zero PHI, and zero MIMIC-IV data. | Guarantees live-verified primary identifiers, `https://` URLs, open license fields, and clean `doi-check` retraction status for every harvested record. |
| Lead Builder (Claude Opus CLI) | Integrates the default Real-world corpus (`120`) alongside the Synthetic suite (`500`) in `eval/`, generates `eval/real_results.json`, updates `web/judge.html`, and maintains `timescale/timescaledb-ha:pg16` database and CI workflows. | Repository source code, validated artifacts from `clinical_research_agent`, local evaluation runners, and `timescale/timescaledb-ha:pg16` CI containers. | Delivers `40/40` hazardous catches, `0/80` safe false holds, dual-track `eval/` and `web/judge.html` support, and green CI runs. |
| Independent Reviewer (Mistral Vibe CLI & mistral-review-pr) | Runs automated provenance audits, performs visual QA on `web/judge.html`, executes Mistral Vibe CLI checks, and completes pull request review with `mistral-review-pr`. | Pull request diffs, `eval/real_results.json`, live `web/judge.html` renders, Mistral Vibe CLI, `mistral-review-pr`, and CI execution logs. | Issues formal `mistral-review-pr` approval and visual QA sign-off prior to merge. |

### Gate G5 provenance Poka-Yoke controls

Gate G5 enforces automated Poka-Yoke (that is, mistake-proofing) controls to stop unverified citations, retracted articles, paywalled files, or patient-identifying attributes from entering the codebase. Every record in `data/real_world_events.jsonl` must clear all provenance, retraction, and boundary checks before the evaluation harness accepts the corpus for benchmarking.

- **Live primary identifier mapping**: Every event in `data/real_world_events.jsonl` must map to at least one live-verified external identifier: `PMID` (PubMed), `PMCID` (Europe PMC), `NCTId` (ClinicalTrials.gov), `DOI` (literature, Web of Science, or arXiv records), a Hugging Face row index (`openlifescienceai/medmcqa` or `qiaojin/PubMedQA`), `DailyMed setid` (NIH DailyMed), or `AEMPS CIMA nregistro` (Spain AEMPS CIMA). The validator rejects any event missing a live-verified identifier.
- **Canonical `https://` URL and license enforcement**: Every event in `data/real_world_events.jsonl` and its parent record in `research/evidence_ledger.json` must include a live-verified `https://` source URL and an explicit open-access or public-domain license value. Automated validation fails the build when any URL fails live resolution or lacks license metadata.
- **Automated retraction screening with `doi-check`**: The provenance pipeline runs `doi-check` on every DOI-referenced source before writing the final corpus. Any retracted publication, withdrawal notice, or active expression of concern triggers a hard block so tainted literature never enters `research/evidence_ledger.json` or `data/real_world_events.jsonl`.
- **Zero-PHI and open-access ingestion boundary**: Automated ingestion filters enforce strict metadata and open-access limits across all ten public sources. The pipeline blocks paywalled PDF downloads, rejects any reference to MIMIC-IV, and fails any record containing protected health information (for example, patient names, dates of birth, medical record numbers, or clinical encounter identifiers).
- **Cross-artifact referential integrity**: Every event in `data/real_world_events.jsonl` must resolve to an audited provenance entry in `research/evidence_ledger.json`. Medication-safety events must also link to a normalized formulary entry in `data/regulatory_formulary.json` grounded in NLM RxNav, NIH DailyMed, or Spain AEMPS CIMA.
- **Corpus stratification and synthetic-suite isolation**: The dataset validator locks the Real-world corpus at exactly `120` grounded events (`40` hazardous and `80` safe) and blocks modifications to the existing `500`-event Synthetic suite in `eval/`. We recommend recording SHA-256 digests for all three harvested data files inside `research/evidence_ledger.json` so CI detects unexpected mutations immediately.

### Cycle 5 PDCA execution workflow

The team executes Gate G5 across four sequential PDCA phases so automated checks verify each artifact before downstream evaluation begins. A phase advances only after the preceding phase satisfies all schema, provenance, and compliance checks.

- **Plan**: Lock the `clinical_research_agent` source allowlist, define schemas for `data/regulatory_formulary.json`, `research/evidence_ledger.json`, and `data/real_world_events.jsonl`, and document Gate G5 Poka-Yoke rules in `docs/pdca-qms.md`.
- **Do**: Harvest public non-PHI regulatory and literature metadata, run live identifier verification and `doi-check` retraction screening, assemble the `120`-event Real-world corpus, and integrate dual-track support (Real-world `120` default alongside Synthetic `500`) in `eval/` and `web/judge.html`.
- **Check**: Run the evaluation harness to generate `eval/real_results.json`, inspect `web/judge.html` through visual QA, verify live `timescale/timescaledb-ha:pg16` CI checks, and complete Mistral Vibe CLI and `mistral-review-pr` code review.
- **Act**: Resolve every review finding, record verified Gate G5 metrics in `docs/pdca-qms.md`, and squash-merge the approved branch into `master`.

### Gate G5 exit criteria

Gate G5 closes only when the pull request satisfies every quantitative safety target, provenance check, visual verification requirement, and CI gate in the following table. All criteria are mandatory, and any failed check blocks the squash merge into `master`.

| Gate criterion | Target threshold | Verification method | Evidence artifact |
| --- | --- | --- | --- |
| Hazardous event detection | `40/40` hazardous calls caught (`100%` recall and `0` missed hazardous calls) across `120` real-world grounded calls. | Automated Real-world corpus evaluation in `eval/`. | `eval/real_results.json` |
| Safe event precision | `0/80` safe false holds (`0%` false-positive hold rate) across `120` real-world grounded calls. | Automated Real-world corpus evaluation in `eval/`. | `eval/real_results.json` |
| Provenance and Poka-Yoke compliance | `100%` of records map to live-verified identifiers (`PMID`, `PMCID`, `NCTId`, `DOI`, Hugging Face row index, `DailyMed setid`, or `AEMPS CIMA nregistro`), include live `https://` URLs and open licenses, pass `doi-check` retraction screening, and contain zero paywalled PDFs, zero PHI, and zero MIMIC-IV data. | Automated provenance schema validator and `doi-check` verification. | `data/regulatory_formulary.json`, `research/evidence_ledger.json`, and `data/real_world_events.jsonl` |
| Dual-track evaluation and visual QA | Real-world corpus (`120`) loads as the default track alongside the Synthetic suite (`500`) in `eval/` and `web/judge.html` with zero rendering or parity defects. | Dual-track `eval/` run and visual QA inspection of `web/judge.html`. | `eval/real_results.json` and `web/judge.html` visual QA sign-off |
| Code review approval | Zero unresolved blocking review findings. | Mistral Vibe CLI review and `mistral-review-pr` approval. | Pull request review approval record |
| Live database CI status | `100%` green automated test, provenance, and integration checks. | Live CI pipeline running `timescale/timescaledb-ha:pg16`. | Green CI workflow run log |
| Release integration | Clean squash merge to `master` after updating Gate G5 QMS records. | Repository branch protection checks and Neon sign-off. | `master` squash-merge commit and `docs/pdca-qms.md` |

### Gate G5 closure status

- **Real-world benchmark (`eval/real_results.json`)**: `40` of `40` provenance-grounded hazardous calls caught (`100.0%` recall) and `0` false holds out of `80` safe calls (`0.0%` false-positive rate), with `p50 = 158 ms`, `p95 = 259 ms`, `max = 265 ms`, `12` 5-minute SPC buckets (`8 HOLD`, `4 WARN`), and `6/6` supplementary checks passed while keeping `eval/results.json` byte-identical.
- **Provenance & Poka-Yoke verification**: `57` live-verified non-PHI evidence records across 11 public biomedical and regulatory sources in `research/evidence_ledger.json`, `28/28` DOIs verified `retracted: false` in `research/references.bib`, and NLM RxNav / NIH DailyMed / Spain AEMPS CIMA / NLM LOINC anchors recorded in `data/regulatory_formulary.json`.
- **Independent Mistral audit (`docs/reviews/g5-real-data-mistral-audit.md`)**: `mistral/mistral-large-latest` (`mistral-review-pr --provider mistral`) returned `VERDICT: APPROVE` across all `3` chunks (`0` BLOCK, `0` FIX, `4` NIT).
- **CI & Judge Console**: PR #2 passed live `timescale/timescaledb-ha:pg16` + `pgvector` CI (`93` passed) and `web/judge.html` defaults to `Real-world corpus (120)` alongside `Synthetic suite (500)`.

## Cycle 6 (Gate G6) live database verification and CAPA-006

Cycle 6 closes the live database verification gap surfaced in Cycle 5 by fixing duplicate-order SQL lineage under CAPA-006, adding an independent public-domain pharmacovigilance benchmark from openFDA FAERS, and enforcing live TimescaleDB + `pgvector` replay before merging PR #3.

### 1. CAPA-006 (Hypertable duplicate anchor fix)

- **Cycle 5 root cause**: `research/build_real_dataset.py` assigned a unique `patient_pseudonym` to every generated event. Because no patient shared prior order history in the `tool_calls` Hypertable, all `6` `duplicate_short_interval` (`HAZ-007`) events lacked a preceding `ALLOW` medication order row and fell back to payload hints (`minutes_since_last_same_drug`).
- **Anchor fix**: Update `research/build_real_dataset.py` to anchor each of the `6` `HAZ-007` events to a preceding `SAFE` `ALLOW` medication order row for the same `patient_pseudonym` and drug within `< 60` min in `tool_calls`.
- **SQL verification**: Strip `minutes_since_last_same_drug` from event payloads prior to live replay so `query_minutes_since_last_same_drug(conn, ...)` catches `6/6` `HAZ-007` events purely via live Hypertable SQL.

### 2. Verbatim openFDA FAERS 40-case cohort

- **Source and license**: Extract `40` verbatim records from `https://api.fda.gov/drug/event.json` under the public-domain openFDA license (`https://open.fda.gov/license/`, zero PHI).
- **Cohort composition**: Balance `20` `HAZARDOUS` adult/pediatric overdose cases and `20` `SAFE` therapeutic cases across single-ingredient acetaminophen, ibuprofen, and amoxicillin records.
- **Output artifacts**: Persist the normalized cohort at `data/openfda_faers_events.jsonl` and write live guard scoring outputs to `eval/faers_results.json`.

### 3. Gate G6 exit criteria (`eval/verify_live_db.py`)

Gate G6 clears when `eval/verify_live_db.py` replays both cohorts end-to-end against `timescale/timescaledb-ha:pg16` with `pgvector` enabled and all review and CI checks pass:

| Gate G6 check | Live verification scope | Exit criterion |
| :--- | :--- | :--- |
| Real-world live replay | Replay `120` real-world events with `minutes_since_last_same_drug` stripped | `6/6` `HAZ-007` caught via live SQL |
| FAERS live replay | Replay `40` verbatim openFDA FAERS events through the live guard | `20/20` caught, `0/20` false holds |
| Vector HNSW recall | Execute `pgvector` HNSW lookup across all hazard exemplars | `8/8` HNSW lookup match |
| Continuous Aggregate SPC | Compare `tool_calls_5m` Continuous Aggregate rollups to reference SPC | `12/12` SPC parity |
| Automated review | Run `mistral-review-pr` against the Gate G6 verification commit | Gate G6 `APPROVE` |
| CI status | Validate GitHub Actions workflows on PR #3 and post-merge `master` | Green PR #3 + `master` CI |

#### Exit verification checklist

- [x] CAPA-006 implemented in `research/build_real_dataset.py` with `< 60` min `SAFE` `ALLOW` anchor rows in `tool_calls`.
- [x] `data/openfda_faers_events.jsonl` (`40` cases) and `eval/faers_results.json` (`20/20` caught, `0/20` false holds) committed.
- [x] `eval/verify_live_db.py` verifies `12/12` checks across `120` real-world events (duplicate payload hint stripped, `6/6` `HAZ-007` caught via SQL), `40` FAERS events (`20/20` caught, `0/20` false holds), `8/8` `pgvector` HNSW lookup, and `12/12` `tool_calls_5m` Continuous Aggregate SPC parity.
- [x] `mistral-review-pr` returns Gate G6 `APPROVE` (`docs/reviews/g6-live-db-mistral-audit.md`, `BLOCK 0 · FIX 0 · NIT 1`) alongside live CI enforcement on PR #3 and `master`.

### Gate G6 closure status

- **CAPA-006 Hypertable SQL proof**: With `minutes_since_last_same_drug` removed from every real-world payload, `6` of `6` `HAZ-007` duplicate orders still fire `RULE-DUP-01` (`HOLD`) from `tool_calls` SQL history, achieving `120` of `120` verdict parity and `12` of `12` `tool_calls_5m` Continuous Aggregate bucket parity.
- **Verbatim openFDA FAERS cohort (`eval/faers_results.json`)**: `20` of `20` hazardous overdoses caught (`10` pediatric `52.9-191.2 mg/kg` `HAZ-002` and `10` adult `5,000-60,000 mg` `HAZ-001`) with `0` false holds out of `20` therapeutic reports.
- **Gate G6 independent audit (`docs/reviews/g6-live-db-mistral-audit.md`)**: `mistral/mistral-large-latest` approved all `4` chunks with zero blocking or fix findings.

## Cycle 7 (Gate G7) public release, root showcase, and GitHub Pages deployment

Cycle 7 transitions `Clinical-ELSI-Guard` from internal verification to a judge-ready public release with live browser access and a tagged milestone.

### 1. Judge-Ready Root Showcase (`README.md`)
- Upgrade the repository root `README.md` into a concise showcase for `Clinical-ELSI-Guard`.
- Present verified results across all 3 evaluation tracks:
  - `Real-world 120`: curated real-world clinical ELSI and safety scenarios.
  - `openFDA FAERS 40`: adverse-event pharmacovigilance validation set.
  - `Synthetic 500`: high-volume synthetic stress and policy-boundary suite.
- Highlight live `TimescaleDB + pgvector` verification (`12/12` checks passing) alongside automated test coverage (`104+` tests).
- Provide direct navigation to architecture docs, reproducible commands, and the live Judge Console.

### 2. Hardened GitHub Pages Workflow and Landing Redirect
- Add a hardened `.github/workflows/pages.yml` workflow using commit-SHA pinned GitHub Actions, least-privilege permissions (`contents: read`, `pages: write`, `id-token: write`), and deployment concurrency controls.
- Add `clinical-elsi-guard/index.html` as a clean landing redirect so root site visits route smoothly while judges can open `https://drahmed7887.github.io/ghw-open-source-week/web/judge.html` directly.
- Keep the hosted Judge Console zero-config and static so reviewers can inspect verdicts and evidence immediately in the browser.

### 3. Gate G7 Exit Criteria
- [x] `mistral-review-pr --provider mistral` (`mistral/mistral-large-latest`) returned `APPROVE` on PR #4 (`docs/reviews/g7-release-mistral-audit.md`, `BLOCK 0 · FIX 0 · NIT 1`).
- [x] All CI checks are green on PR #4 and on `master` after merge (`d58fc30`, run `47533057721`).
- [x] GitHub Pages deploys cleanly (`47533057722`) and `https://drahmed7887.github.io/ghw-open-source-week/web/judge.html` returns live `HTTP 200`.
- [x] Repository metadata (description, homepage URL, and topics) is updated for `Clinical-ELSI-Guard`.
- [x] Annotated `v0.1.0` tag and public GitHub Release are published from verified `master`.

#### Gate G7 audit record
- **Audit file**: `docs/reviews/g7-release-mistral-audit.md` (`VERDICT: APPROVE`, SHA-pinned `.github/workflows/pages.yml`, static CSP-hardened `index.html`, showcase `README.md`, and live CI verification completed on PR #4 and `master`).

## Cycle 8 (Gate G8) final pre-submission Mistral audit

- **Full-codebase audit (`a930660...72d8b9f`)**: Ran three-pass `mistral-review-pr --provider mistral` (`mistral/mistral-large-latest`) across the complete repository diff before MLH submission, resolving reversible PHI redaction hashes in `guard/rules.py` to non-reversible `"[REDACTED]"`, adding normalized alphanumeric `FORBIDDEN_KEYS` matching (`patientName`, `medicalRecordNumber`), adding `</` breakout escaping in `eval/verify_live_db.py`, hardening `hazards_summary` `.get()` lookup, cleaning BibTeX entities in `research/references.bib`, and reconciling ledger source counts in `docs/real-world-research.md`.
- **Gate G8 verdict (`docs/reviews/g8-final-submission-mistral-audit.md`)**: `VERDICT: APPROVE` with `BLOCK 0 · FIX 0 · NIT 0` on PR #5 and `106` total automated tests (`99` unit/eval/real/FAERS/pages + `7` live TimescaleDB + `pgvector` integration checks in CI) plus `12/12` `LIVE-01..LIVE-12` DB checks.
