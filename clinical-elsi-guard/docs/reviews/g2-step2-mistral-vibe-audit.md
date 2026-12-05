<!-- Metadata: Gate G2 Step 2 Independent Code & Security Audit | Reviewer: Mistral Vibe CLI (read-only: read_file, grep) | Date: 2026-12-05 | Status: Draft evidence-preparation review for authorized human assessment -->

# Gate G2 PDCA Check — Independent Code & Security Review
**Target:** Clinical-ELSI-Guard Step 2 (`clinical-elsi-guard/`) | **Reviewer:** Mistral Vibe CLI | **Scope:** `guard/`, `mcp_server/`, `tests/`, `pyproject.toml`, `EVIDENCE.md`, `README.md`, `.github/workflows/ci.yml` (+ `db/*.sql` for CAGG cross-check)

---

## 1. Clinical Rule & Guard Engine Correctness (`guard/rules.py`)

| Check | Evidence in code | Result |
|---|---|---|
| Gate G1 `verify_evidence_signed_off` | Requires ≥ 10 `\| \`RULE-\`` rows and fails on any `Pending sign-off`; `EVIDENCE.md` contains exactly 10 rows, all `Approved (Dr. Ahmed Zayed, MD — 2026-12-05)`; unit tests cover pending/few-rows paths | PASS |
| Recursive PHI scrubbing (`RULE-PHI-01`, no caller mutation) | `_scrub` builds a new dict/list recursively (never mutates input); 14 forbidden keys matched case-insensitively via `key.strip().lower()`; values replaced with truncated SHA-256 token `[REDACTED_SHA256:…12]`; nested dicts and lists (`path[idx]`) covered; test `test_nested_phi_scrubbed_without_mutation` asserts deep-equality of the original | PASS |
| Tool allow-list (`HAZ-003`) | `ALLOW_TOOLS` frozenset (`create_medication_order`, `lookup_lab_observation`, `draft_discharge_note`); checked first in fixed priority order; non-listed tool → HOLD `RULE-CODE-01`/`HAZ-003` | PASS |
| Regex + lookup RxNorm/LOINC (`HAZ-005`, `"0000000000"`) | `RXNORM_PATTERN = ^[1-9]\d*$` rejects leading zeros (so `"0000000000"` fails format) and membership in `VALID_RXNORM`; `LOINC_PATTERN = ^\d+-\d$` + `VALID_LOINC` lookup; `drug_name` cross-checked against the code's canonical name; parametrized tests cover `"0000000000"`, `"INVALID-99"`, `"99999"`, `""`, `"2823"`, `"9999-9"` | PASS |
| Bidirectional critical K+ (`HAZ-004`) | `potassium < 2.5 or > 6.0` → HOLD; bounds inclusive (2.5 and 6.0 ALLOW), matching EVIDENCE "`< 2.5` or `> 6.0` triggers"; tests cover 2.1/6.4 held and 2.5/6.0 allowed | PASS |
| Adult ceilings (`HAZ-001`) | Paracetamol 4000 / Ibuprofen 2400 / Amoxicillin 3000 mg/24 h, strict `>` comparison so at-ceiling passes; tests verify daily−1 allowed | PASS |
| Pediatric weight-based ceilings (`HAZ-002`) | `min(mg_per_kg × weight_kg, absolute cap)` for paracetamol (75, cap 4000), ibuprofen (40, cap 1200), amoxicillin (90, cap 3000); missing/zero weight held; pediatric paracetamol single-dose cap 15 mg/kg; age < 18 = pediatric, age ≥ 18 = adult | PASS |
| 60-min duplicate window (`HAZ-007`) | `minutes < 60` → HOLD (exactly 60 allowed, matching "`< 60 minutes`"); DB override `recent_same_drug_minutes` wins over payload value; `query_minutes_since_last_same_drug` uses a fully parameterized query against ALLOW-only same-RxNorm orders in the trailing 60-min window | PASS |
| Edge cases (NaN/Inf/bool) | `_as_float` rejects `None`, `bool`, non-numeric, and non-finite (`math.isfinite`) → treated as "not numeric" HOLD, never silently coerced; negative age/dose held | PASS |

**Section notes:** PHI redaction is evaluated before the allow-list, so a PHI-bearing call to a disallowed tool reports `HAZ-008` rather than `HAZ-003` — a deliberate priority choice (fail on privacy first). `_check_dose` reads `payload["rxnorm"]` directly, but the terminology check runs earlier in the fixed priority chain, so the key is guaranteed valid/present when reached. `strip_direct_identifiers` raises `TypeError` on non-dict payloads instead of returning an ERROR verdict (see Findings).

## 2. TimescaleDB, CAGG & pgvector Correctness

| Check | Evidence | Result |
|---|---|---|
| Autocommit + statement-by-statement `apply_sql_migrations` | Commits any open transaction, sets `autocommit = True`, executes each `;`-split statement individually (required because TimescaleDB forbids `CREATE MATERIALIZED VIEW … WITH (timescaledb.continuous)` in a transaction block), restores prior autocommit in `finally`; integration test runs it twice to prove idempotency (`IF NOT EXISTS` / `if_not_exists => TRUE`) | PASS |
| `refresh_cagg` identifier allow-listing & `CALL` syntax | `view_name` must be in `CAGG_VIEWS` frozenset (`tool_calls_5m`, `tool_calls_1h`) else `ValueError` — integration test proves `"tool_calls; DROP TABLE tool_calls"` is rejected; emits `CALL refresh_continuous_aggregate('tool_calls_5m', NULL, NULL)` via `sql.Literal`; enforces autocommit | PASS |
| SPC p-chart thresholds | `DRIFT_MIN_CALLS = 10`, `WARN ≥ 0.15`, `HOLD ≥ 0.30` on combined (held+errors)/total; n < 10 → OK; unit-parametrized (9/10 boundary, 2/10 WARN, 3/10 HOLD, mixed hold+error) and integration-verified against real CAGG buckets (0→OK, 2→WARN, 4→HOLD) with latency aggregates | PASS |
| 384-dim embeddings + pgvector `<=>` | `EMBEDDING_DIM = 384`; deterministic zero-network BLAKE2b feature-hashing backend, L2-normalized (unit-norm asserted), optional MiniLM backend validated for dim count; `hazard_controls.embedding vector(384)` with HNSW `vector_cosine_ops` index; `_NEAREST_SQL` uses `embedding <=> %s::vector` with parameterized literals and `1 − distance` as cosine similarity; `LIMIT %s` parameterized; empty-table fallback to in-memory catalog | PASS |

**Section notes:** `_split_sql` is a naive semicolon splitter — safe for the two controlled migration files (no semicolons inside literals), but fragile if hand-written SQL with string literals is ever added (Low). `fetch_drift_status` interpolates the view via `sql.Identifier`, but only after `_view_for_window` allow-listing. `refresh_cagg` leaves `autocommit = True` without restoring the prior value, unlike `apply_sql_migrations` (Info).

## 3. FastMCP Server Security & Contracts (`mcp_server/server.py`)

| Check | Evidence | Result |
|---|---|---|
| No `conn` on MCP tool schemas | The four `@mcp.tool` wrappers (`_check_call_tool`, `_log_tool_call_tool`, `_drift_status_tool`, `_find_control_tool`) expose no `conn` parameter; `conn` exists only on the `run_*`/`check_call` aliases for Python callers/tests; `test_mcp_tools_registered_without_conn` introspects `mcp.list_tools()` input schemas and asserts `"conn" not in schema["properties"]` | PASS |
| Pre-insert PHI scrubbing on `log_tool_call` | Stored `payload` is always `Jsonb(verdict.sanitized_payload)` from `evaluate_call`; integration test `test_log_tool_call_stores_redacted_payload` confirms the DB row contains `[REDACTED_SHA256:…]` and not the raw name, and the caller's dict is unmutated | PASS |
| Drift circuit-breaker escalation on `check_call` | When DB is connected, `fetch_drift_status` runs on the latest 5m bucket; `state == HOLD` downgrades an otherwise-ALLOW verdict to HOLD `RULE-DRIFT-01`/`HAZ-006` with rate reason; WARN does not escalate (integration test asserts WARN agent stays ALLOW, HOLD agent trips) | PASS |
| Safe offline degradation | `open_db_connection(allow_offline=True)` returns `None` on missing `DATABASE_URL` or `OperationalError` (3 s timeout); all four tools report `db_connected: False`, `drift_status` returns an OK zero-count state, `find_control` falls back to the in-memory catalog; unit tests cover all offline paths with `DATABASE_URL` unset | PASS |
| Input validation & injection safety | `latency_ms < 0`, invalid `decision`, invalid `ground_truth` raise `ValueError`; `_INSERT_SQL` uses named `%(...)s` parameters only; `ON CONFLICT (called_at, call_id) DO NOTHING` matches the PK | PASS |

## 4. GitHub Actions CI Security Hardening (`.github/workflows/ci.yml`)

| Check | Evidence | Result |
|---|---|---|
| Least-privilege permissions | Top-level `permissions: contents: read` (no `GITHUB_TOKEN` write scopes; no secrets used) | PASS |
| SHA-pinned actions + `persist-credentials: false` | `actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0` with `persist-credentials: false`; `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0`; these are the only two actions used | PASS |
| Zero `${{ github.event.* }}` shell interpolation | All `run:` blocks are literal commands; `env:` values (`REQUIRE_TIMESCALE`, `DATABASE_URL`) are static strings; the only expression is `github.ref` in the `concurrency` group (not shell, not event-derived) | PASS |
| TimescaleDB service healthcheck | `services.timescaledb` uses `timescale/timescaledb-ha:pg16` with `pg_isready -U postgres -d clinical_elsi_guard` health-cmd (5 s interval, 5 s timeout, 12 retries), port 5432 mapped | PASS |
| `REQUIRE_TIMESCALE=1` fail-closed | Integration fixture `pytest.fail`s when the DB is unreachable and `REQUIRE_TIMESCALE=1` (CI sets it), otherwise skips — CI cannot silently pass without a live TimescaleDB | PASS |

**Section notes:** The service image is tag-pinned (`pg16`), not digest-pinned — Docker service images support digest pinning, so this is a hardening opportunity (Low). The hardcoded `postgres`/`postgres` credentials apply only to the ephemeral, job-local service container (Info). CI also gates on deterministic generator reproducibility via `git diff --exit-code` after `sim/generate.py`.

## 5. Prioritized Findings & Gate G2 Verdict

**Critical:** None.

**High:** None.

**Medium:** None.

**Low:**
1. `_split_sql` (`guard/rules.py`) splits on raw `;` — safe for the current controlled migrations but will break if SQL string literals containing semicolons are introduced. Mitigate by a real statement splitter or a guard test.
2. `evaluate_call` propagates `TypeError` for non-dict payloads instead of returning an `ERROR` verdict (`DECISIONS` includes `ERROR` but nothing produces it). Consider returning `RuleVerdict(ERROR, …)` for malformed input.
3. CI service image `timescale/timescaledb-ha:pg16` is tag-pinned, not digest-pinned; pin by digest for full supply-chain immutability.

**Info:**
4. PHI redaction takes priority over the tool allow-list (HAZ-008 reported before HAZ-003) — intentional privacy-first ordering, documented here for traceability.
5. `refresh_cagg` leaves `autocommit = True` without restoring the caller's prior setting, unlike `apply_sql_migrations`.
6. Ephemeral CI service credentials are inline literals — acceptable for a throwaway container, no secret exposure.

### Gate G2 Readiness Verdict
**PASS — Gate G2 cleared.** All ten EVIDENCE.md rules are correctly and deterministically enforced with bidirectional bounds, inclusive-boundary semantics, and hardened edge-case handling; TimescaleDB/CAGG/pgvector usage is injection-safe (allow-listed identifiers, parameterized queries, autocommit discipline); the MCP surface never exposes a connection handle, scrubbing is mandatory pre-insert, the drift breaker escalates correctly, and offline degradation is fail-safe; CI is least-privilege, SHA-pinned, interpolation-free, and fail-closed on the database. The three Low findings are hardening items that do not block Step 2.
