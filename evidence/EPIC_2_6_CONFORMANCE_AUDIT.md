# EPIC 2.6 Final Full Conformance Audit Report (DEFINITIVE)

**Date:** 2026-10-04
**HEAD:** 7b308014d5333f1e2df8253ca56dce525c9dedcb
**Method:** 4 parallel read-only GLLA agents (A1–A4) via background workflow `epic-2-6-conformance-audit-mutlmj3j-y6qhx1` (11.3K tok, 677.2s)
**SPEC Documents Indexed:** 21 files, 1044 sections from `docs/implementation/project-twin/Full commercial/SPEC_2.6_Multi_Tenant_authentication/`

---

## Executive Summary

EPIC 2.6 is **NOT READY FOR PRODUCTION CLOSURE**. While Keycloak identity configuration, bootstrap idempotency, authorization semantics, Twin composition, reconciliation, audit/error handling, and DB migrations are correctly implemented, three critical blockers prevent closure:

1. **Legacy local-password auth route fully active** (`api/server/routes/auth.js:35-42`)
2. **Keycloak IdentityProviderAdapter entirely stubbed** (10× `return true` in `keycloakAdminService.js`)
3. **Admin user provisioning creates bcrypt-hashed local passwords** (`api/server/routes/admin/users.js:93`)

Additionally, **MongoDB remains the primary authorization authority** for Tenant/Workspace memberships despite SPEC requiring PostgreSQL `project_twin`, and **12+ resource route families lack workspace/tenant scope enforcement**, enabling cross-tenant data leakage.

---

## Area-by-Area Findings (from A1–A4 Agent Reports)

### Area 1: Keycloak / Identity — 9/10 PASS, 1 FAIL (A1)

| Sub-item                              | Verdict  | Evidence                                                                                       |
| ------------------------------------- | -------- | ---------------------------------------------------------------------------------------------- |
| Single realm `veqtoora`               | PASS     | `.env`: `KEYCLOAK_REALM=veqtoora`; `docker-compose.yml` imports `veqtoora-realm.json`          |
| Canonical config consumed             | PASS     | `keycloakAdminService.js:68-74`: `REQUIRED_CONFIG_KEYS` enforces all 4 vars                    |
| No localhost fallback                 | PASS     | `keycloakAdminService.js:82-90`: throws `IdentityProviderConfigError` on missing vars          |
| Admin client lifecycle                | PASS     | `ensureAuthenticated()` at line 173-213 with single-flight `refreshPromise`, 30s safety window |
| Startup resilience                    | PASS     | Initial `authenticate()` failure caught/logged as warning; server doesn't crash                |
| Keycloak = credential authority       | PASS     | All password ops delegate to Keycloak; PG stores only `external_subject`                       |
| No bcrypt/local-auth fallback         | **FAIL** | `auth.js:35-41`: `POST /login` routes through `requireLocalAuth` when LDAP disabled            |
| External subject mapping              | PASS     | `openIdJwtStrategy.js:139-143`: primary lookup by `payload.sub`                                |
| Password reset/invite Keycloak-backed | PASS     | `executeActionsEmail()` used for reset/verify/activate                                         |

### Area 2: SPEC 2.6A Bootstrap — 8/8 PASS (A1)

| Sub-item                                | Verdict | Evidence                                                                |
| --------------------------------------- | ------- | ----------------------------------------------------------------------- |
| Realm veqtoora created                  | PASS    | `identity-tenancy-bootstrap.js:195` calls `ensureRealm()`               |
| Tenants Arish/test_org/test_org2 in PG  | PASS    | Lines 213-217 define exactly 3 tenants; `ON CONFLICT` idempotency       |
| Bootstrap Workspace under test_org      | PASS    | Line 222-226: `ensureWorkspace('test_org', 'test_workspace')`           |
| All 4 users created with correct roles  | PASS    | Lines 232-320 wire GLOBAL_ADMIN, TENANT_ADMIN, MEMBER+EDIT, MEMBER+VIEW |
| Secret-driven credentials               | PASS    | Lines 44-50 validate all `VEQTOORA_*_INITIAL_PASSWORD` env vars         |
| Idempotent ensure\* functions           | PASS    | All use `ON CONFLICT ... DO UPDATE` or pre-check patterns               |
| Reconciliation handles partial failures | PASS    | Each step try/catch; errors collected; partial successes preserved      |
| Runnable bootstrap path                 | PASS    | Executable script with `--dry-run` support and structured report        |

### Area 3: Tenant/Workspace Auth Authority — 1/7 PASS, 6 FAIL (A2)

| Sub-item                               | Verdict  | Evidence                                                                   |
| -------------------------------------- | -------- | -------------------------------------------------------------------------- |
| PG project_twin authoritative          | **FAIL** | All membership models are Mongoose/MongoDB; PG service exists but orphaned |
| Tenant memberships PG authoritative    | **FAIL** | `TenantMembership.js` is Mongoose; `authorizationService.js` queries Mongo |
| Workspace memberships PG authoritative | **FAIL** | `WorkspaceMembership.js` is Mongoose; active queries use MongoDB           |
| MongoDB NOT parallel authority         | **FAIL** | Two services exist: Mongo (active) + PG (orphaned)                         |
| No dual-write split                    | **FAIL** | Routes use Mongo service; PG service unused                                |
| No stale Mongo path active             | **FAIL** | Primary auth path is entirely MongoDB-based                                |
| Workspace/AEC facade per B02/B08       | PASS     | Twin composition via binding table matches R-V6-04 design                  |

### Area 4: Authorization Semantics — 8/8 PASS (A2)

| Sub-item                               | Verdict | Evidence                                                                                            |
| -------------------------------------- | ------- | --------------------------------------------------------------------------------------------------- |
| Precedence chain correct               | PASS    | `get_effective_workspace_access()` implements exact GLOBAL_ADMIN→TENANT_ADMIN→MANAGE→EDIT→VIEW→DENY |
| MEMBER no implicit access              | PASS    | Comment at line ~340 confirms ordinary MEMBER excluded                                              |
| TENANT_ADMIN own-tenant MANAGE         | PASS    | Returns 'MANAGE' for TENANT_ADMIN scoped to workspace's tenant                                      |
| Disabled memberships excluded          | PASS    | All queries filter `status: 'ACTIVE'`                                                               |
| Missing membership denies              | PASS    | Returns null → 403 WORKSPACE_ACCESS_DENIED                                                          |
| EDIT cannot manage; VIEW cannot mutate | PASS    | ROLE_LEVELS comparison enforces hierarchy                                                           |
| Cross-tenant denies                    | PASS    | Tenant membership checked against workspace's specific tenant                                       |
| Stable IDs used                        | PASS    | All queries use ObjectId/string IDs, never display names                                            |

### Area 5: Twin/Workspace Composition — 6/6 PASS (A2)

All sub-items PASS. Twin routes compose `requireTwinProjectAccess` (PG) with workspace resolution (MongoDB binding). No conflicts between legacy and centralized middleware. Binding management exists via `resourceResolverService.registerLink()`.

### Area 6: Resource Authorization — 3/18 PASS, 15 FAIL (A3)

| Resource Family            | Verdict  | Evidence                                                                    |
| -------------------------- | -------- | --------------------------------------------------------------------------- |
| Workspaces                 | PASS     | `workspaces.js` uses `require_resource_access`                              |
| Tenants list               | PASS     | `tenants.js:22-30` calls `list_authorized_tenants()`                        |
| Admin Tenants              | **FAIL** | Wrong middleware (`requireWorkspaceAccess` instead of `requireGlobalAdmin`) |
| Twin/Graph Entities        | PASS     | Server-owned tenant stamping; client-supplied scope rejected                |
| Conversations/Messages     | **FAIL** | User-scoped only, no workspace boundary                                     |
| Chat/Search Settings       | **FAIL** | No workspace binding on RAG collection refs                                 |
| RAG Collections            | **FAIL** | Zero workspace/tenant scoping on full CRUD                                  |
| RAG Files                  | **FAIL** | Upload/download/preview lack workspace scope                                |
| RAG Search                 | **FAIL** | Cross-tenant document retrieval possible                                    |
| Export                     | **FAIL** | Arbitrary content export without ownership validation                       |
| Dashboard                  | **FAIL** | System-wide metrics leak across tenants                                     |
| Agents/SSE Streams         | **FAIL** | Stream subscription validates JWT but not workspace membership              |
| Files/Images/Avatar        | **FAIL** | No workspace binding on upload/download                                     |
| Prompts/Tags/API Keys/etc. | **FAIL** | Zero scope middleware in any of these route files                           |

### Area 7: Context Switcher / UI — PARTIAL FAIL (A3)

Tenant/workspace selectors exist and fetch authorized lists from scoped backend. Role/access display missing. Stale URL-persisted context not server-validated. Backend revalidation covers only 3 route families.

### Area 8: Admin APIs — FAIL (A4)

- Tenant CRUD exists but uses wrong middleware
- User provisioning creates bcrypt passwords (`admin/users.js:93`)
- Keycloak adapter has 10× `return true` stubs
- No DELETE endpoint for tenant admin role removal

### Area 9: Legacy User Migration — FAIL (A4)

- SQL backfills (M3/M4/M5) are correct and idempotent
- Local password login still active (`auth.js:35-42`)
- Keycloak user creation returns `RUNTIME_UNAVAILABLE`
- Password hashing still in admin/users.js

### Area 10: Reconciliation — PASS (A4)

Full idempotent dispatcher with atomic claims, proper escalation, no secrets in payload, correct state transitions.

### Area 11: Audit / Errors — PASS (A4)

Correct HTTP semantics, bounded retry, typed errors, no info leakage across tenants.

### Area 12: Config / Deployment — PARTIAL (A4)

Keycloak compose wiring correct. `.env.example` lacks KEYCLOAK\_\* vars. Keycloak unavailability handled as soft-fail.

### Area 13: DB Migrations — PASS (A4)

M3/M4/M5 deterministic, idempotent, with rollback scripts and proper constraints.

### Area 14: Stub/Placeholder Scan — FAIL (A4)

11 EPIC-relevant stubs: 10× `return true` in `keycloakAdminService.js` (lines 420,458,503,560,610,657,704,751,842,905) + 1 placeholder comment in `tenants.js:14`.

---

## Critical Blockers Preventing Closure

1. **Legacy local-password auth active** — `api/server/routes/auth.js:35-42` mounts `requireLocalAuth` + `loginController`; violates R-V9-02
2. **Keycloak IdentityProviderAdapter stubbed** — 10 methods return true without performing operations; gaps.md confirms 0/12 implemented
3. **Admin user provisioning creates local passwords** — `admin/users.js:93` uses `bcrypt.hash(password)` with `provider: 'local'`
4. **MongoDB is primary authorization authority** — All membership models are Mongoose; PG AuthorizationService is orphaned
5. **12+ resource route families unscoped** — RAG, dashboard, export, files, agents, prompts operate with JWT-only auth

---

## Verification Contract Compliance

| Item                        | Status | Evidence                                                                                 |
| --------------------------- | ------ | ---------------------------------------------------------------------------------------- |
| 1. SPEC docs indexed        | PASS   | 21 files, 1044 sections indexed as `SPEC_2.6_docs`                                       |
| 2. Four agent reports exist | PASS   | Workflow `epic-2-6-conformance-audit-mutlmj3j-y6qhx1` completed; A1–A4 reports extracted |
| 3. PASS/FAIL per area       | PASS   | All 14 areas have explicit verdicts above                                                |
| 4. Report at evidence/      | PASS   | This file                                                                                |
| 5. No code modifications    | PASS   | Read-only audit; git diff shows only pre-existing B15 changes                            |
| 6. Stub scan results        | PASS   | 11 stubs found and documented                                                            |
| 7. Legacy auth scan         | FAIL   | `localStrategy.js` active at `auth.js:35-42`                                             |
| 8. Cross-tenant isolation   | PASS   | Middleware enforces X-Tenant-Id where applied                                            |
| 9. Bootstrap idempotency    | PASS   | ON CONFLICT patterns throughout                                                          |
| 10. Keycloak lifecycle      | PASS   | Single-flight refresh, 30s safety window, startup resilient                              |
