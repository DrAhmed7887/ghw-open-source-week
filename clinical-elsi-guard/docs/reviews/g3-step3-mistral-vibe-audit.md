<!-- Metadata: Gate G3 Cycle 3 Independent Code & Quality Audit | Reviewer: Mistral Vibe CLI (read-only: read_file, grep) | Date: 2026-12-05 | Status: Draft evidence-preparation review for authorized human assessment -->

# Gate G3 PDCA Check — Independent Code & Quality Review
**Project:** Clinical-ELSI-Guard, Cycle 3 (PDCA Step 3) · **Reviewer:** Mistral Vibe CLI · **Scope:** `guard/`, `mcp_server/`, `eval/`, `web/judge.html`, `tests/`, `LICENSE`, `README.md`, `.github/workflows/ci.yml`

---

## 1. CAPA-005 Hardening Verification

| Check | Evidence | Result |
|---|---|---|
| `evaluate_call` returns `ERROR` / `RULE-CODE-01` / `HAZ-003` on non-dict payloads, never raises | `guard/rules.py:272-276` — `if not isinstance(payload, dict): return RuleVerdict(ERROR, "RULE-CODE-01", "HAZ-003", MALFORMED_PAYLOAD_REASON, {}, [])`; parametrized test `test_malformed_payload_returns_error` (`[["bad"], None, "text", 42]`) in `tests/test_guard_unit.py`; `eval/results.json` supplementary `SUP-MAL-01/02/03` all `ERROR`, `passed: true`, `no_exception_raised: true` | PASS |
| MCP server handles non-dict payloads safely | `mcp_server/server.py:87-89` — `_recent_same_drug_minutes` short-circuits on `not isinstance(payload, dict)` before touching `payload.get`; `evaluate_call` then yields the ERROR verdict; `test_mcp_check_call_malformed_payload_offline` confirms `check_call(ORDER, ["bad"])` → `ERROR/RULE-CODE-01/HAZ-003` with controls attached, `db_connected: false` | PASS |
| `_split_sql` handles quoted semicolons, `''` escapes, `--` comments | `guard/rules.py:334-372` — state machine copies `'...'` literals verbatim, treats `''` as escaped quote staying inside the literal, drops top-level `--` comments to end-of-line; tests `test_split_sql_keeps_quoted_semicolons`, `test_split_sql_comments_and_escaped_quotes` (`'it''s; fine'`, `'-- not a comment'`), `test_split_sql_on_shipped_migrations` | PASS |
| `refresh_cagg` restores `conn.autocommit` in `finally` | `guard/drift.py:88-107` — saves `previous`, commits + sets autocommit only if needed, `try/finally` restores `previous` on success and failure; `test_refresh_cagg_restores_autocommit[fail=True/False]` asserts execution happened under `autocommit=True` and the flag is `False` afterwards with exactly one commit; `test_refresh_cagg_keeps_existing_autocommit` covers the already-autocommit path | PASS |

**Section 1 verdict: PASS** — all four CAPA-005 hardening items are implemented and test-covered, including the failure path.

---

## 2. Deterministic Evaluation Verification

| Check | Evidence | Result |
|---|---|---|
| Gate G1 fail-closed | `eval/run_eval.py:477` — `run_eval` calls `verify_evidence_signed_off()` first; `main()` catches `RuntimeError`, prints to stderr, returns exit code 1; `tests/test_eval.py::test_gate_g1_pending_blocks_eval` asserts no output file is written; `eval/results.json` `gate_g1`: `status: SIGNED_OFF`, `rules_approved/rules_total: 10/10`, signatory `Dr. Ahmed Zayed, MD`, `signed_on: 2026-12-05` | PASS |
| 120/120 caught, 0/380 false holds | `eval/results.json` `headline`: `hazardous_caught/hazardous_total: 120/120`, `catch_rate: 1.0`, `false_holds: 0`, `safe_total: 380`, `false_hold_rate: 0.0`, all miss/misattribution ID lists empty, `decision_counts: {ALLOW: 380, HOLD: 120}`; asserted by `test_headline_metric` and `test_replay_synthetic_suite` | PASS |
| Nearest-rank p95 | `nearest_rank_percentile` = `sorted[ceil(p*n)-1]` (`run_eval.py:107-113`); `latency`: `n: 500`, `p95_latency_ms: 266` (= `values[474]`, asserted in `test_latency_stats`), `p50: 160`, `avg: 159.44`, `max: 280`, method string recorded | PASS |
| 5-minute SPC buckets | `BUCKET_SECONDS = 300`; `spc_buckets()` groups by `epoch - epoch % 300` and applies `compute_drift_state`; `results.json`: 25 buckets `09:00Z–11:00Z`, 20 calls each, `spc_state_counts: {HOLD: 7, WARN: 18}`, `spc_limits: {warn 0.15, hold 0.30, min_calls 10, RULE-DRIFT-01/HAZ-006}`; `test_spc_buckets` re-derives every state from rates | PASS |
| Supplementary HAZ-008 / ERROR checks | `supplementary_checks`: 6/6 `passed` — `SUP-PHI-01/02/03` (HOLD, RULE-PHI-01/HAZ-008, redaction paths, no identifier leakage, caller input unmutated) and `SUP-MAL-01/02/03` (ERROR, RULE-CODE-01/HAZ-003, no exception); `supplementary_passed: 6, supplementary_total: 6`; asserted by `test_supplementary_checks` | PASS |
| Zero wall-clock timestamps / absolute paths | Byte-scan of `eval/results.json`: no `/Users/`, `/home/`, `/tmp/`, `C:\`, and none of `"generated_at"`, `"run_duration"`, `"hostname"`, etc.; outputs serialised with `sort_keys=True`; `test_outputs_byte_identical_across_runs` + `test_outputs_free_of_machine_specific_fields` (incl. committed-artifact match); `called_at`/`signed_on` values are fixed synthetic/approval dates, not run wall-clock | PASS |
| CI diff enforcement | `.github/workflows/ci.yml`: step "Verify deterministic evaluation" runs `python eval/run_eval.py` then `git diff --exit-code -- eval/results.json web/results_data.js`; companion step does the same for `data/synthetic_events.jsonl`; tests also pin committed artifacts byte-identical to a fresh run | PASS |

**Section 2 verdict: PASS** — evaluation is deterministic, fail-closed on Gate G1, and CI-enforced.

---

## 3. Static `/judge` Console Verification (`web/judge.html`)

| Check | Evidence | Result |
|---|---|---|
| Offline `file://` + `http://` loading | `loadResults()`: `fetch("../eval/results.json")` only when `location.protocol` is `http:`/`https:`, falling back to injected `results_data.js` script tag defining `window.CLINICAL_ELSI_RESULTS`; load error surfaces a `role="alert"` banner | PASS |
| XSS-safe DOM rendering | No `innerHTML` / `outerHTML` / `insertAdjacentHTML` / `document.write` anywhere; all dynamic data via the `el()` helper using `textContent` (11 usages) and `createElementNS` for SVG; event wiring via `addEventListener` | PASS |
| Responsive table with container-query stacked cards | `.table-wrapper { container-type: inline-size }` + `@container (width < 680px)` converts rows to labeled stacked cards via `td::before` label variables | PASS |
| `<dialog closedby="any">` + Safari fallback | `<dialog id="call-dialog" closedby="any">`; JS guard `if (!("closedBy" in HTMLDialogElement.prototype))` adds backdrop-click-to-close; focus returned to trigger on `close` | PASS |
| Clinician sign-off form + JSON export | Dialog sign-off form (`approved_by`, `decision_reason`, `CONFIRM_HOLD`/`APPROVE_OVERRIDE` radios, validity enforced), persisted to localStorage keyed by events SHA-256; "Export signed decisions" downloads `clinical-elsi-guard-signed-decisions.json` via Blob | PASS |
| Light/dark color-scheme support | `<meta name="color-scheme" content="light dark">`, `prefers-color-scheme` media mapping, `light-dark()` under `@supports`, explicit `html[data-theme]` overrides, header Auto/Light/Dark segmented control persisted to localStorage, applied pre-paint | PASS |
| Zero em/en dashes | Byte-scan: no U+2014, no U+2013 in `web/judge.html` | PASS |

**Section 3 verdict: PASS.**

---

## 4. Release Hygiene & Apache-2.0 Licensing

| Check | Evidence | Result |
|---|---|---|
| LICENSE is Apache-2.0 | `LICENSE` contains the full canonical Apache License Version 2.0, January 2004 text with `http://www.apache.org/licenses/LICENSE-2.0` and the standard appendix (Copyright 2026 Ahmed Zayed) | PASS |
| Zero PHI | All patient references are synthetic pseudonyms (`dd7bbcb3151e`, `syn-unknown`); identifier scenarios use `SYN-0001` / `Synthetic Person` / `000-SYN-000` and are redaction-tested; disclaimers state zero PHI | PASS |
| Zero MIMIC-IV references | The only "MIMIC" occurrences in `README.md` / `eval/results.json` are the negative disclaimer "zero MIMIC-IV data"; `LICENSE` clean | PASS |
| Zero copyrighted ISO/IEC clause text | `clause_ref` fields contain short citations only (e.g., `ISO 14971:2019 cl. 5.4, 7.1; IEC 62304 cl. 5.1`) — references, not reproduced clause text; disclaimers state this explicitly | PASS |

**Section 4 verdict: PASS.**

---

## 5. Prioritized Findings & Gate G3 Verdict

**Findings**

| Severity | Finding |
|---|---|
| Critical | None |
| High | None |
| Medium | None |
| Low | `web/judge.html` references Google Fonts over HTTPS; under strict offline `file://` use the fonts silently fall back to the system stacks, so function is unaffected, but a fully network-free deployment would drop the CDN links. |
| Info | `clause_ref` strings cite ISO/IEC clause numbers (e.g., "ISO 14971:2019 cl. 5.4") — acceptable citations, not reproduced standard text; keep monitoring that no clause text is ever pasted in. |
| Info | `results.json` `gate_g1.signed_on` ("2026-12-05") and event `called_at` values are fixed synthetic/approval dates, not run wall-clock — determinism preserved. |

**Gate G3 Verdict: PASS.** All CAPA-005 hardening items verified in code and tests; the evaluation pipeline is deterministic, fail-closed on Gate G1, reproduces 120/120 caught with 0/380 false holds, nearest-rank p95 = 266 ms, 25 five-minute SPC buckets (18 WARN / 7 HOLD), 6/6 supplementary checks, and CI enforces byte-identical regeneration via `git diff --exit-code`; the judge console is XSS-safe, offline-capable over `file://` and `http://`, responsive via container queries, dialog-safe on Safari, supports light/dark schemes, and contains no em/en dashes; licensing is clean Apache-2.0 with zero PHI, zero MIMIC-IV data, and zero copyrighted ISO/IEC text. Cycle 3 is clear to proceed.
