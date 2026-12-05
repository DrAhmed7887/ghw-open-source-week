<!-- Metadata: Gate G5 Real-World Research Corpus Independent Audit | Reviewer: mistral-large-latest via api.mistral.ai (mistral-review-pr) | Date: 2026-12-05 | Status: PASS (VERDICT: APPROVE) -->

# Gate G5: Independent Mistral Audit Report (Cycle 5 / PR #2)

**Gate:** G5 (Real-World Clinical & Regulatory Research Corpus)
**Reviewer:** `mistral/mistral-large-latest` via `mistral-review-pr --provider mistral`
**Date:** 2026-12-05
**Overall Verdict:** **APPROVE** (`BLOCK 0 · FIX 0 · NIT 4`)
**Scope:** PR #2 code, CI workflow, research builder, evidence ledger (`57` records across 11 public sources), bibliography (`28/28` non-retracted DOIs), regulatory formulary snapshot, dual-track evaluator (`eval/run_eval.py`), `web/judge.html`, `tests/test_real_corpus.py`, and Cycle 5 QMS documentation.

<!-- mistral-review-pr:sha=offline-2a8a78d1be97 -->
## Mistral PR review

| | |
|---|---|
| PR | `#2` |
| Head SHA | `offline-2a8a78d1be97` |
| Provider / model | `mistral` / `mistral-large-latest` |
| Chunks | 3 |
| Findings | BLOCK 0 · FIX 0 · NIT 4 |
| **VERDICT** | **APPROVE** |

### Chunk 1/3 (.github/workflows/ci.yml, clinical-elsi-guard/README.md, clinical-elsi-guard/SPEC.md +6 more) → **APPROVE**

This chunk is primarily documentation, CI wiring, a static regulatory metadata snapshot, and a new deterministic real-world evaluation path in `eval/run_eval.py`. The CI steps regenerate both datasets and both result bundles and diff-check all four outputs, the new `run_real_eval` mirrors the existing fail-closed synthetic pipeline (Gate G1 sign-off check, deterministic serialization, SHA-256 provenance of inputs), and the packaging change adds the new `research` package consistently. I found no real bugs, security flaws, broken tests, or regressions in the shown code.

No findings.

VERDICT: APPROVE

### Chunk 2/3 (clinical-elsi-guard/research/build_real_dataset.py, clinical-elsi-guard/research/evidence_ledger.json, clinical-elsi-guard/research/references.bib) → **APPROVE**

Reviewed the dataset builder, evidence ledger, and bibliography. The builder is deterministic (fixed seed), produces the documented 80/40 split across all six failure modes, uses only hashed pseudonymous IDs with no network or PHI, and every hazard key referenced exists in the ledger. The only issues are cosmetic BibTeX data-quality nits.

1. [NIT] clinical-elsi-guard/research/references.bib (Sandes_2026 entry) - raw HTML tags `<scp>WHO AWaRe</scp>` embedded in the title field make the entry malformed for BibTeX parsers - strip the tags and write "WHO AWaRe Classification" plainly.
2. [NIT] clinical-elsi-guard/research/references.bib - inconsistent citation keys (`Marcian__2026` has a double underscore) and `volume={Volume 18}` includes the literal word "Volume" - normalize keys and the volume field.

No blocking issues.

VERDICT: APPROVE

### Chunk 3/3 (clinical-elsi-guard/tests/test_real_corpus.py, clinical-elsi-guard/web/judge.html) → **APPROVE**

Summary: This chunk adds a 252-line real-corpus test suite and a substantial judge.html update (dual dataset tracks, formulary band, provenance dialog, per-track sign-off storage). The tests are thorough and deterministic; the JS routes all untrusted data through `textContent` and restricts external links to `https://` with `noopener noreferrer`. I found no blocking issues.

1. [NIT] clinical-elsi-guard/tests/test_real_corpus.py:247 - `test_real_eval_gate_g1_blocks` hardcodes the exact sign-off string "`Approved (Dr. Ahmed Zayed, MD — 2026-12-05)`" from EVIDENCE.md; any edit to that line silently makes the `replace(..., 1)` a no-op and the test would fail confusingly (or pass vacuously if the gate check changed). Fix: locate the sign-off line with a regex (e.g. `re.sub(r"`Approved[^`]*`", "`Pending sign-off`", text, count=1)`) and assert the substitution actually occurred.
2. [NIT] clinical-elsi-guard/web/judge.html (createAudit.load) - switching dataset tracks resets `decision`/`hazard`/`query` filter state but not `sortKey`/`sortDir`, so the sort order silently carries over between the real and synthetic corpora. Fix: include `sortKey: "call_id", sortDir: "ascending"` in the `Object.assign(state, ...)` reset.

VERDICT: APPROVE
