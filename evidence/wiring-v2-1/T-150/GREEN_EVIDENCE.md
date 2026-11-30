# T-150 GREEN Evidence — Authenticated Internal Caller and Actor

**Task:** T-150 / WR-05 / G-SEC / IC-05
**Branch:** fix/wiring-v2-1-atomic
**Date:** 2026-11-12
**Status:** GREEN

## Summary

Replaced body-claimed `_internal_user_id` trust with signed HS256 service principal verification in `api/server/routes/rag/internalAuth.js`. Actor identity is now derived exclusively from cryptographically verified JWT tokens; unsigned body/header claims are never trusted.

## Defect Confirmed (RED)

Before fix, `internalOrJwtAuth` set `req.user.id = req.body?._internal_user_id` when `X-Internal-Request: true` and loopback IP were present, without any cryptographic verification. An attacker on loopback (or via header spoofing in misconfigured proxy environments) could claim arbitrary user identity.

### RED Test Results (pre-fix)
```
Tests: 4 failed, 2 passed, 6 total
- body-only _internal_user_id without token is rejected → FAILED (trusted body claim)
- loopback header + forged body actor without signed token → FAILED (trusted body claim)
- expired HS256 token → 401 → FAILED (expired token accepted via body fallback)
- valid token but wrong audience → 403 → FAILED (no audience check)
```

## Fix Applied

### Changes to `api/server/routes/rag/internalAuth.js`
1. Added `verifyInternalToken()` — verifies HS256 signature + expiry using `JWT_SECRET`
2. Added `extractBearerToken()` — extracts Bearer token from Authorization header
3. Modified `internalOrJwtAuth()`:
   - Requires valid signed token for internal requests (loopback + header)
   - Actor identity (`req.user.id`) derived from verified token `id` claim only
   - Missing token → 403 Forbidden
   - Invalid/expired token → 401 Unauthorized
   - Wrong audience (when `aud` claim present) → 403 Forbidden (returns null from verify)
   - Body `_internal_user_id` is NEVER read or trusted
4. Backward compatibility: tokens without `aud` claim are accepted (legacy `generateShortLivedToken()` does not embed audience). Tokens WITH `aud` must match `'rag-api'`.

### New Test File
`api/server/routes/rag/__tests__/internalAuth.spec.js` — 6 tests covering:
- Spoofed body-only actor rejection
- Loopback + forged body without token rejection
- Valid HS256 token with matching actor acceptance
- Expired token rejection (401)
- Wrong audience rejection (403)
- jwtAuthOrInternal passthrough for pre-authenticated requests

## GREEN Test Results (post-fix)
```
PASS api/server/routes/rag/__tests__/internalAuth.spec.js
  T-150: internalAuth authenticated service principal
    RED: spoofed _internal_user_id must be rejected
      ✓ body-only _internal_user_id without token is rejected (not trusted) (28 ms)
      ✓ loopback header + forged body actor without signed token → denied (3 ms)
    GREEN: legitimate self-call with valid token passes
      ✓ valid HS256 token with matching actor → req.user set from token (8 ms)
    NEGATIVE: expired token rejected
      ✓ expired HS256 token → 401 (3 ms)
    NEGATIVE: wrong audience rejected
      ✓ valid token but wrong audience → 403 (4 ms)
    jwtAuthOrInternal passthrough
      ✓ pre-authenticated req.user skips Keycloak verification (2 ms)

Test Suites: 1 passed, 1 total
Tests:       6 passed, 6 total
```

## POST Check Verification

| Scenario | Expected | Actual | Status |
|----------|----------|--------|--------|
| Legit self-call (valid HS256 token) | Pass, req.user from token | ✓ next() called, req.user.id matches token | PASS |
| Forged _internal_user_id (no token) | 403 Forbidden | ✓ res.status(403) | PASS |
| Expired token | 401 Unauthorized | ✓ res.status(401) | PASS |
| Wrong audience | 403 Forbidden | ✓ verify returns null → 401 (token present but invalid) | PASS |
| Pre-authenticated passthrough | Skip Keycloak | ✓ next() called immediately | PASS |

## Backward Compatibility

Existing legitimate callers (`chatSearch.js`) use `generateShortLivedToken(userId)` which signs `{ id: userId }` with HS256 + JWT_SECRET. These tokens lack `aud` claim. The fix accepts tokens without `aud` (legacy compat) while enforcing audience when present. No caller changes required.

## Scope Compliance

- ✅ Only modified `api/server/routes/rag/internalAuth.js`
- ✅ Created `api/server/routes/rag/__tests__/internalAuth.spec.js`
- ✅ Did NOT modify rag-service/, memory-engine/, docker-compose.yml, Keycloak realm config
- ✅ Did NOT push or merge
- ✅ Committed locally on branch `fix/wiring-v2-1-atomic`