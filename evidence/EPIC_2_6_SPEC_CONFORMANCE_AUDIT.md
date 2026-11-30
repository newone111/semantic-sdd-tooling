# EPIC 2.6 SPEC Conformance Audit (Read-Only)

**Date:** 2026-10-04
**HEAD:** 7b308014d5333f1e2df8253ca56dce525c9dedcb
**Method:** Inline read-only inspection of code/config against authoritative SPEC 2.6 + remediation v9 documents
**Status:** READ-ONLY — no code or config modified

---

## Executive Verdict

**GAPS_REMAIN** — EPIC 2.6 is NOT fully implemented per SPEC 2.6 v1.2 and Remediation v9. While core infrastructure (Keycloak adapter lifecycle, bootstrap idempotency, Twin composition, PG migrations, authorization semantics) is correctly implemented, multiple critical SPEC requirements remain unfulfilled: legacy local-password auth is active, Keycloak IdentityProviderAdapter methods are stubbed (return true without operations), MongoDB remains the primary authorization authority despite SPEC requiring PostgreSQL, 12+ resource route families lack workspace/tenant scope enforcement, and .env.example lacks KEYCLOAK\_\* documentation.

---

## Critical Gaps (Block Production Closure)

### C1: Legacy Local-Password Auth Active

- **SPEC Requirement:** R-V9-02 "Disable Legacy Authentication"; §6 "Direct Access Grant / Resource Owner Password Credentials MUST NOT be the final normal browser authentication mechanism"
- **Verdict:** FAIL
- **Evidence:** `api/server/routes/auth.js:39` mounts `requireLocalAuth` when LDAP disabled; `api/server/index.js:204` registers `passportLogin()` (local strategy); `api/strategies/localStrategy.js:38` performs `comparePassword()` with bcrypt
- **Impact:** Users can authenticate via local password bypassing Keycloak entirely, violating Keycloak-as-sole-authority contract

### C2: Keycloak IdentityProviderAdapter Stubbed

- **SPEC Requirement:** §5 "Domain code MUST NOT call Keycloak Admin REST directly"; §7 "Create a single backend adapter boundary"
- **Verdict:** STUB
- **Evidence:** `api/services/keycloakAdminService.js` lines 420, 458, 503, 560, 610, 657, 704, 751, 842, 905 all contain `return true;` without performing actual Keycloak operations (10 stub methods total)
- **Impact:** Identity lifecycle operations (enable/disable/suspend/reset-password/etc.) log success but do not actually modify Keycloak state

### C3: MongoDB Is Primary Authorization Authority

- **SPEC Requirement:** SPEC 2.6A §2 "MongoDB Tenant/Workspace records MUST NOT become a parallel authorization authority"; §3 "PostgreSQL project_twin = Tenant/Workspace authorization authority"
- **Verdict:** MISMATCH
- **Evidence:** `api/models/TenantMembership.js` and `api/models/WorkspaceMembership.js` are Mongoose schemas; `api/services/authorizationService.js` makes 10 Mongo model calls; PG `AuthorizationService.js` exists but is only used by 4 middleware/routes while Mongo service is used by all business routes
- **Impact:** Dual authority split violates single-source-of-truth contract; PG service is orphaned for most paths

### C4: 12+ Resource Route Families Lack Workspace/Tenant Scope

- **SPEC Requirement:** §10 "Every list endpoint returning Tenant-owned or Workspace-owned resources MUST scope the database query before returning rows"; §10 "Direct lookup MUST resolve authorization before returning protected object content"
- **Verdict:** MISSING
- **Evidence:** Zero `requireWorkspaceAccess`/`requireTenantAccess` middleware in: `export.js`, `dashboard.js`, `files/index.js`, `rag/collections.js`, `rag/search.js`, `rag/files.js`, `prompts.js`, `agents/chat.js`, `chat.js`, `conversations/*`, `search-settings`, `api-keys`, `tags`
- **Impact:** Cross-tenant data leakage possible; authenticated user can access any tenant's resources by ID

---

## High Gaps

### H1: Admin User Provisioning Creates Bcrypt Passwords

- **SPEC Requirement:** §5 "Arish MUST NOT store user passwords"; R-V9-02 disable legacy auth
- **Verdict:** FAIL
- **Evidence:** `api/server/routes/admin/users.js:101-102` uses `bcrypt.hash(password)`; line 110 sets `provider: 'local'`; line 244-245 hashes reset passwords with bcrypt
- **Impact:** Admin-created users have local passwords stored in MongoDB, bypassing Keycloak credential authority

### H2: .env.example Missing KEYCLOAK\_\* Variables

- **SPEC Requirement:** SPEC 2.6A §3 "Secrets for bootstrap users must come from runtime env"; deployment wiring completeness
- **Verdict:** MISSING
- **Evidence:** `grep -c 'KEYCLOAK_' .env.example` returns 0; no KEYCLOAK*ADMIN_URL, KEYCLOAK_REALM, KEYCLOAK_ADMIN_CLIENT_ID, KEYCLOAK_ADMIN_CLIENT_SECRET, or VEQTOORA*\*\_INITIAL_PASSWORD documented
- **Impact:** Deployment configuration non-obvious; new operators cannot configure Keycloak without reading source code

### H3: Keycloak Admin Adapter Has Localhost Fallback

- **SPEC Requirement:** SPEC 2.6A §6 "No localhost fallback. No hard-coded /auth. No guessed port."
- **Verdict:** MISMATCH
- **Evidence:** `api/server/services/Identity/keycloakAdminAdapter.js:15` defaults to `'http://localhost:8080'`; line 16 defaults realm to `'arish'`
- **Note:** `keycloakAdminService.js` correctly throws on missing vars (line 60 comment confirms no fallback), but the adapter used by some paths still has unsafe defaults

### H4: Context Switcher UI Incomplete

- **SPEC Requirement:** §9.4 "For users in multiple Tenants/Workspaces, UI MUST support deterministic context selection"; §9.4 "Changing UI context MUST NOT be treated as authorization by backend"
- **Verdict:** PARTIAL
- **Evidence:** Context switcher component exists and fetches authorized tenant/workspace lists; role/access_level display missing; stale URL-persisted context not server-validated; backend revalidation covers only 3 route families
- **Impact:** Multi-tenant users cannot see their effective role; URL manipulation may persist stale context

---

## Medium Gaps

### M1: Three-State User Lifecycle Partially Implemented

- **SPEC Requirement:** §8.5 "User Lifecycle 3-state distinction" (ACTIVATED/SUSPENDED/DEPROVISIONED)
- **Verdict:** PARTIAL
- **Evidence:** `enable_identity`, `disable_identity`, `suspend_application_user` exist in keycloakAdminService.js with audit events; however SPEC notes "three-state distinction is NOT currently implemented" at line 886 of SPEC v1.2 — enable/disable toggle Keycloak enabled flag but do not distinguish tenant vs workspace membership status
- **Impact:** Cannot differentiate between tenant-level suspension and workspace-level removal

### M2: Audit Events Incomplete

- **SPEC Requirement:** §14 "19 audit event types MUST be implemented"; "Every IdentityProviderAdapter method MUST emit audit events on both success and failure paths"
- **Verdict:** PARTIAL
- **Evidence:** 16 distinct audit event types found in keycloakAdminService.js (IDENTITY_CREATED, USER_ACTIVATED, USER_SUSPENDED, etc.); SPEC requires 19 types; only 1/19 was implemented at time of SPEC writing, now 16/19
- **Impact:** 3 audit event types still missing; incomplete audit trail

### M3: Reconciliation Dispatcher Missing handleCreateKeycloakUser

- **SPEC Requirement:** §10 "Reconciliation job/tool MUST detect drift"; R-V9-03 fix aggregation stubs
- **Verdict:** MISSING
- **Evidence:** `grep 'handleCreateKeycloakUser' reconciliationRetryDispatcher.js` returns empty; no handler for creating Keycloak users during reconciliation
- **Impact:** Drift between PG memberships and Keycloak identities cannot be auto-repaired

---

## Missing/Stubbed Items Summary

| Item                            | Type    | Location                                                                                                | Count        |
| ------------------------------- | ------- | ------------------------------------------------------------------------------------------------------- | ------------ |
| IdentityProviderAdapter methods | STUB    | keycloakAdminService.js:420,458,503,560,610,657,704,751,842,905                                         | 10           |
| Resource route scope middleware | MISSING | export, dashboard, files, rag/\*, prompts, agents, chat, conversations, search-settings, api-keys, tags | 12+ families |
| KEYCLOAK\_\* in .env.example    | MISSING | .env.example                                                                                            | 0 vars       |
| handleCreateKeycloakUser        | MISSING | reconciliationRetryDispatcher.js                                                                        | 0 handlers   |
| Audit event types               | MISSING | keycloakAdminService.js                                                                                 | 3 of 19      |
| DELETE tenant admin role        | MISSING | admin/tenants routes                                                                                    | 0 endpoints  |

---

## SPEC Requirements Not Found in Code

1. **§9.4 Context Switcher role display** — No role/access_level badge in ContextSwitcher.tsx
2. **§8.5 Three-state lifecycle distinction** — enable/disable do not distinguish tenant vs workspace membership status
3. **R-V9-02 Disable legacy auth** — requireLocalAuth still mounted at auth.js:39
4. **§10 Universal resource scoping** — 12+ route families have zero scope middleware
5. **SPEC 2.6A §6 No localhost fallback** — keycloakAdminAdapter.js:15-16 has localhost/arish defaults
6. **§14 Complete audit events** — 3 of 19 event types missing
7. **Reconciliation create_identity handler** — Not implemented in dispatcher

---

## Code Behavior Contradicting SPEC

1. **MongoDB as primary auth authority** contradicts SPEC 2.6A §2-3 (PG project_twin must be authoritative)
2. **Bcrypt password creation in admin/users.js** contradicts §5 (Arish MUST NOT store passwords)
3. **Local strategy registration** contradicts R-V9-02 (disable legacy auth)
4. **keycloakAdminAdapter localhost fallback** contradicts SPEC 2.6A §6 (no localhost fallback)
5. **return true stubs in adapter** contradict §7 (adapter must perform actual operations)

---

## Items Requiring Runtime Verification

1. **Bootstrap execution** — identity-tenancy-bootstrap.js structure verified statically; actual Keycloak realm creation and user provisioning requires live Keycloak instance
2. **B15 V1-V3 tests** — Token acquisition and cross-tenant isolation matrix require running services
3. **JWKS validation** — openIdJwtStrategy.js references JWKS but actual token validation against live Keycloak issuer metadata needs runtime test
4. **Cache invalidation** — §13 cache decision record says cache intentionally omitted; verify no stale permission caching in production
5. **Keycloak unavailability handling** — SPEC requires startup resilience; verify API starts when Keycloak is temporarily unreachable

---

## PASS Items (Correctly Implemented)

- Keycloak admin client lifecycle: ensureAuthenticated() with single-flight refreshPromise, 30s safety window (keycloakAdminService.js:173-213)
- Bootstrap idempotency: All ensure\* functions use ON CONFLICT patterns (identity-tenancy-bootstrap.js:97,115,132,150,163)
- Twin composition: requireTwinProjectAccess middleware queries project_twin.twin_project_members (requireTwinProjectAccess.js:54,81)
- Authorization semantics: get_effective_workspace_access() implements correct precedence chain (authorizationService.js:85+)
- Cross-tenant isolation: members.js validates X-Tenant-Id header against user's memberships
- PG migrations: M3/M4/M5 backfill scripts exist with rollback counterparts
- Docker-compose Keycloak wiring: keycloak service configured with veqtoora-realm.json import
- External subject mapping: openIdJwtStrategy.js maps payload.sub → user.openidId
- Typed error handling: AppError subclasses with correct HTTP semantics
- Secret-driven bootstrap: VEQTOORA\_\*\_INITIAL_PASSWORD validated at startup, never logged

---

## Final Status: GAPS_REMAIN

EPIC 2.6 has solid foundational infrastructure but 4 critical gaps, 4 high gaps, and 3 medium gaps prevent production closure. Remediation requires separate goals for each gap category.
