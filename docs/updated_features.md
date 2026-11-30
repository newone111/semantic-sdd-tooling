# Arish-v4 Consolidation — Updated Features

## Architecture Change

Extracted standalone Blueprints/Takeoff/BOM-BOQ and Form-Filling/ZeroReport modules into separate submodule repositories. Main Arish-v4 serves as the unified shell with nginx reverse proxy routing.

## Removed (archived to `archive/blueprints-formfilling` branch)

- Blueprints, Takeoff, FormFilling, FormFillingV2, ZeroReport controllers, routes, services, models
- form-filling-agent (old) service + Dockerfile
- All related data-provider query hooks, types, keys
- Feature flags: `feature_takeoff`, `feature_form_filling`
- Image analysis cron, git hooks Docker setup
- SearXNG certs volume, SEARXNG\_\* env vars, old SSL cert config

## Added

| Area                       | Details                                                                                                                 |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| **Submodules**             | `bom-boq` (3 workers + web UI), `form-filling-agent-new` (FastAPI + Celery)                                             |
| **Docker services (5)**    | bom-boq-api, bom-boq-worker-ml, bom-boq-worker-vlm, bom-boq-web, bom-boq-flower                                         |
| **Docker services (3)**    | ff-app, ff-worker, ff-frontend                                                                                          |
| **Infrastructure**         | arish-redis (Redis 7), minio (S3-compatible storage), vectordb (PostGIS)                                                |
| **Monitoring**             | otel-collector, Prometheus, Grafana (shared across all modules)                                                         |
| **Nginx proxy**            | `/bom-boq/` → bom-boq-web, `/bom-boq/api/` → bom-boq-api, `/form-filling/` → ff-frontend, `/form-filling/api/` → ff-app |
| **Feature flags**          | `feature_bom_boq`, `feature_form_filling_new`                                                                           |
| **LLM Gateway task types** | `bom_boq_vlm`, `form_filling` (added to SystemModelSetting schema + validation)                                         |
| **Model assignments**      | TaskModelAssignment frontend supports bom_boq_vlm + form_filling task-type selection                                    |

## Environment Variables

- `FERNET_KEY` — Fernet encryption key for secure data serialization
- `MEMORY_ENGINE_URL` — memory-engine service URL (api/ff-app/tfp-app/ff-worker; when set, RAG routes to memory engine instead of rag_api)
- `INTERNAL_API_KEY` — shared-secret for memory-engine X-Internal-Key auth gate
- `RERANK_ENABLED` — memory-engine rerank toggle (off = <50ms retrieval, on = UCRA precision)
- `EMBED_MODEL_ID`, `EMBED_DIM` (768) — memory-engine embedding config via LLM gateway

## Volumes

- `redis_data`, `bom_boq_uploads`, `minio_data` (added); `zero_report_uploads` (removed)
- `falkordb_data` (added)

## Memory Engine (Hierarchical — replaces flat RAG)

- **L1**: Valkey (existing `arish-redis`) — working memory / session
- **L2+L3**: FalkorDB (`arish-falkordb`, Redis 8.6.3 + module) — per-tenant graph + vector (768d)
- **L4**: PostgreSQL (existing `vectordb`, `memory_engine` schema) — outbox, document_registry (composite PK), procedural_memory, RLS
- **Endpoints**: `/ingest` (sync embed+store), `/query` (vector→rerank→graph hop), `/fill-template`, `/version/invalidate`; X-Internal-Key auth
- **Async**: outbox worker builds entity graph (MENTIONS edges), retries on failure, SKIP LOCKED claim
- **Bi-temporal versioning**: `is_current` filtered at every hop; v2 ingest invalidates v1
- **Migration**: 16,739 pgvector chunks → FalkorDB (no re-embedding, 768-dim reuse)
- **rag_api**: DEPRECATED (kept for rollback)

## Context Orchestration — Gates G4/G9 + Observability (2026-08-27)

- **G4 final coverage integrity**: `assertFinalCoverageIntegrity` + `computeCoverageStates`
  in `api/server/services/Search/chatSearch.js`; `validateFinalCoverage` cross-check
  in `api/server/services/Context/contextManifest.js`. A matter is covered only when
  its evidence is final-model-visible.
- **G9 endpoint parity**: `contextManifest` reference (manifestId, planId,
  finalModelVisibleEvidenceIds, policyMode, searchMode, parity) stored on
  `request.js`, `chatV1.js`, `responses.js`, and `openai.js` — no route stores the
  opaque pre-budget `searchContext` string as proof of visibility.
- **P11.1 metrics** (`api/server/services/Context/metrics.js`): low-cardinality
  counters — orchestration requests/outcomes, retrieval stable codes, packing
  completeness, final-payload validation failures, continuation passes,
  citation/support outcomes, manifest parity failures, cache hits/invalidations.
- **P11.2 secure audit** (`api/server/services/Context/audit.js`): structured records
  with IDs, versions, hashes, allocations, excluded reasons, matter coverage, model/
  tokenizer versions, and exact manifest references. Document text is hashed — never
  emitted verbatim.
- **P11.3 alerts** (`api/server/services/Context/alerts.js`): eight alarm conditions —
  RAG-only fail-open, final payload overflow, manifest parity mismatch, stale
  generation served, tokenizer mismatch, regulated truncation reached, unsupported
  claim delivered, candidate collapse ratio.
- **§23 rollback gate** (`api/server/services/Context/rollbackGate.js`): route-by-route
  `CONTEXT_ORCHESTRATION_V2` flag; regulated traffic fails closed when v2 is disabled
  (never silently downgrades to lossy legacy).
- **G12 regression**: `ScrapingService.spec.js` (missing `generateCacheId` mock) and
  `ProviderService.spec.js` (constructor-function mock + SearXNG fetch assertion)
  now green.

## SPEC-v5 Audit Remediation (2026-08-27)

- **R1 regulated-mode enforcement**: `enforceSystemBudget`/`truncateMemoryZone`/
  `truncateToolCallOutputs` are policy-aware (`policyMode` from the context
  manifest). Regulated traffic fails closed (`SYSTEM_ZONE_OVER_BUDGET`,
  `REGULATED_MEMORY_ZONE_TRUNCATION`, `REGULATED_TOOL_OUTPUT_OVER_BUDGET`) —
  no substring cuts, no `[TOOL OUTPUT OMITTED]`. `client.js` no longer
  hardcodes `policy: 'standard'`.
- **R2 observability wiring**: `audit.js`, `alerts.js`, `shadowComparator.js`,
  `rollbackGate.js` are wired into `request.js` (previously dead-but-claimed).
  Rollback gate returns `503 CONTEXT_V2_REQUIRED` when v2 is disabled for
  regulated traffic.
- **R3 legacy retirement**: legacy `/query` router unmounted from
  `memory-engine/app/main.py`; `MemoryEngine/client.js` dead `query()`
  removed; `inMemoryEvidence.js` uses canonical `/v1/query`; `patch_main.py`
  deleted; all `%s` printf logging in `chatSearch.js` replaced with template
  literals. Tracker: `docs/planning/memory_engine/IM1-removal.md`.
- **R4 artifacts**: startup rerank-config coherence log; static
  legacy-elimination CI (`legacy-elimination.spec.js`); wiring inventory
  (`docs/planning/memory_engine/wiring-inventory.md`); DoD register corrected.

## R4 Remediation (fix/r4-remediation-w1, SPEC_Core_R4_remediation_v1)

Delivered (all mutation-proven, ledgers in `.evidence/core-engine/R4/v4.5/remediation/`):

- **Scope enforcement (R4R-100/110):** tenant/project scope asserted before evaluation; over-limit snapshots degrade to UNRESOLVED + bounded instead of raising; typed missing-evidence IDs; no wildcard constraints.
- **Claim store (R4R-200):** `CanonicalContradictionStore` is a read-only projection with scope validation and deterministic derived timestamps.
- **Invariant engine (R4R-300):** four real invariant kinds; UNKNOWN first-class; closed-world rules require a named authority.
- **Minimisation (R4R-400):** greedy evidence minimisation with per-step proofs; `as_of` validity filtering and ontology validation in the fingerprint identity.
- **Frontier (R4R-410):** decisiveness computed by leave-one-out replay against a frozen, hash-pinned corpus.
- **Projections/traversal/budgets/memory (R4R-500):** four frozen layers, governed traversal bounds, enforced wall_ms/context_tokens/steps budgets, `DecisionMemory.history()`.
- **Decision API (R4R-600):** 5 twin-core endpoints + 5 BFF routes with server-owned tenancy and scope-override rejection.
- **Decision UI (R4R-610):** evaluate → certificate → replay → history journey at `project-twin/:projectId/decisions`, with build artifact proof.
- **Oracle integrity (R4R-700):** all 21 safe cases mutation-proven (43 ledger rows, 43 RED).
- **Inherited regression (R4R-710):** 259 python + 332 TS + 9 client selectors executed; infra-gated work BLOCKED with reasons; 2 PRE_EXISTING FalkorDB-timeout suites with proving commits.

Still blocked (not claimed):

- Durable Decision Memory persistence over `project_twin.*` needs a migration file as a separate approval request (in-memory stores are process-local).
- Live-DB proof (Postgres/FalkorDB) for DB-gated suites; BFF `?depth=` is accepted but not forwarded end-to-end (recorded, not fixed).
- Independent closure (R4R-990) — requires a closer who is not the implementer; self-closure is forbidden.

## R4 Remediation v2 — evidence consolidation (SPEC_Core_R4_remediation_v2)

Gap-report correction and gate hardening. The v1 gap report registered 37 findings; **33 were
retracted as false positives** after the evidence tree was actually traversed. Root cause: the v1
audit did not look under `.evidence/core-engine/R4/v4.5/remediation/` and invented directory paths
(`R4-900/`) for artifacts that are files (`R4-900_gate_verdict.json`).

Delivered:

- **Approval provenance (`R4V2-100`):** `AUTHORIZATION_RECORD.json` written from the operator's
  in-session approval. Clears `G-R4-E0` only — it explicitly refuses to self-clear E4/E6.
- **Progress ledger (`R4V2-110`):** `PROGRESS.md` with verified baseline, 33-entry retraction ledger,
  and honest `NOT_READY` status.
- **Dispatch policy (`R4V2-120`):** serialized-only policy encoded in `OWNER_LOCK_MATRIX.json`.
  `CHECK_PARALLEL_DISPATCH.py` deliberately NOT created — no parallel dispatch occurred, so it would
  be untested dead code. Preconditions for future parallel dispatch are written down.
- **R4 G1–G20 gate registry (`R4V2-200/210`):** `scripts/gates/r4_g1_g20.py`, 20 named gates, each
  citing the file/selector it inspects. A gate that inspects zero targets is `BLOCKED`, never `PASS`.
  Self-tests reject vacuous PASS, illegal `SKIP` status, and blind gates. Current run: 19 PASS,
  1 BLOCKED (G18 adapter), 0 FAIL.
- **Derived gate verdicts (`R4V2-300`):** `scripts/r4_gate.py` no longer hard-codes E0/E4/E6 or the
  final verdict; all are derived from on-disk artifacts. Five negative controls confirm it rejects
  missing approval, smuggled gate clearance, forged closure, injected FAILs, and vacuous PASS.

Still blocked (not claimed):

- `G-R4-E4` is `FAIL` on one gate: G18 (`adapter_present_for_existing_consumers`) found no adapter
  symbol in R4 services. This is a true negative — the symbol is genuinely absent — and BLOCKED is
  not promoted to PASS.
- `G-R4-E6` remains `PENDING`: independent closure requires a non-implementer.
- Original-tier authority (live Postgres/FalkorDB, deployment) still not granted for 6 AC rows.

## R4 Remediation v5 — release closure: gate READY (SPEC_Core_R4_remediation_v3)

**Supersedes the v2 section above.** That section's "Still blocked" list is no longer accurate:
all three items it names are resolved. Final state: **gate verdict READY, all 14 gates PASS**
(see `.evidence/core-engine/R4/v4.5/R4-900/machine_gate_verdict.json` for the authoritative
current verdict rather than a count restated here, which goes stale on intermediate commits).

Delivered:

- **Local-equivalent CI (`ci_mode: LOCAL_EQUIVALENT`).** The SPEC specifies LOCAL_EQUIVALENT
  (`remediation_v1:59`, Annex C `:1342`), not a hosted CI service. `scripts/r4_local_ci.py` runs the
  five gate-critical suites and writes a head-bound evidence record; `G-R4-E5` consumes it. The gate
  previously printed "CI proof not collected here" with no mechanism to ever collect it — a
  permanent FAIL by construction.
  Current record: **599 tests** — 187 python / 346 twin-context / 35 client / 11 dispatch-checker /
  20 G1–G20.
- **Tamper-evident CI evidence.** An independent closer proved the first version was _fail-open_:
  a fabricated record (every suite `PASS`, `passed: 0`) certified as "green, 0 tests passed". Now a
  `PASS` suite requires a positive parsed count, `failed` may never be positive, the aggregate must
  equal the sum of suite counts, and it must clear a sanity floor. All fabrication probes reject.
- **Dispatch checker implemented.** `scripts/CHECK_PARALLEL_DISPATCH.py` is a real §0D
  disjointness checker (14 shared lock domains, required-field validation, empty-list attestation,
  ancestor/descendant overlap), proven by 11 mutation self-tests. The v2 decision to skip it as
  "untested dead code" is reversed — an unimplemented §0D mandate is not a satisfied one.
- **Owner-lock matrix populated.** 16 owner entries derived from real git history: 36 write paths,
  242 read paths, 19 fixtures, 36 interface hashes — not an empty `SERIALIZED_ONLY` stub.
- **37/37 remediation gaps closed** with per-gap probes in `W0_DELTA.json` (7 CRITICAL, 6 HIGH,
  16 MEDIUM, 8 LOW).
- **Original-tier ACs executed.** The six previously `BLOCKED_ORIGINAL_TIER` rows were run against
  live Postgres/FalkorDB/twin-core infrastructure, not left deferred.
- **Gate defects found by independent review and fixed:** E5 was self-defeating (`SELF_WRITTEN` did
  not match the real write paths, so the gate dirtied the tree with its own output and failed on
  it); G13 read a retired disposition layout and the old `todos` key; two divergent closure
  artifacts meant E6 and G-R4V1-05 could evaluate different records.
- **`G-R4V1-01` corrected.** The frozen row said "All 37 disposition.json files" — 37 is the _gap_
  count, not the TODO count. Amended to state the requirement directly.
- **`r4_local_ci.py --check`** now accepts an ancestor record with zero source drift, matching the
  gate; previously the CLI could never return 0 for a committed record.

Honest residuals (disclosed, not hidden):

- `AMBIENT` still excludes one non-R4 tooling artifact (`.pi-lens.json`) from the dirty check; any
  exclusion that fires is named in the E5 note.
- `G-R4-E2` reports `161 skipped` — by design, it runs `-t R4R-600` (8 of 169 BFF tests match the R4
  scope). The gate rejects a zero-match run as `NO R4R-600 TESTS EXECUTED`.
- Owner-lock dispatch policy remains `SERIALIZED_ONLY`: two-writer dispatch requires a per-pair
  packet passing `CHECK_PARALLEL_DISPATCH` with exit 0.
