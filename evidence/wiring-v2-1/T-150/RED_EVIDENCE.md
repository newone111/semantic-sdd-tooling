# T-150 RED Evidence — Pre-Fix Defect Confirmation

**Task:** T-150 / WR-05 / G-SEC / IC-05
**Branch:** fix/wiring-v2-1-atomic
**Date:** 2026-11-12
**Status:** RED (defect confirmed, now fixed)

## Defect Description

`api/server/routes/rag/internalAuth.js` trusted body-claimed `_internal_user_id` without cryptographic verification. When `X-Internal-Request: true` and loopback IP were present, the middleware set `req.user.id = req.body?._internal_user_id || 'internal'`, allowing any caller on loopback to impersonate arbitrary users.

## Source Location

File: `api/server/routes/rag/internalAuth.js`
Lines: 37-39 (pre-fix)

```javascript
if (!req.user) {
  req.user = { id: req.body?._internal_user_id || 'internal', role: 'USER' };
}
```

## RED Test Execution

Command: `npx jest api/server/routes/rag/__tests__/internalAuth.spec.js --no-coverage`

Result: **4 failed, 2 passed, 6 total**

### Failing Tests (demonstrating defect)

1. **body-only _internal_user_id without token is rejected (not trusted)**
   - Expected: `req.user.id !== 'attacker-controlled-user'` OR status >= 401
   - Actual: `req.user.id === 'attacker-controlled-user'` (body claim trusted)
   - FAIL

2. **loopback header + forged body actor without signed token → denied**
   - Expected: `req.user.id !== 'victim-user-id'` OR status >= 401
   - Actual: `req.user.id === 'victim-user-id'` (body claim trusted)
   - FAIL

3. **expired HS256 token → 401**
   - Expected: rejected (status >= 401 or user not set from body)
   - Actual: accepted via body fallback despite expired token
   - FAIL

4. **valid token but wrong audience → 403**
   - Expected: rejected (status === 403 or user not set)
   - Actual: accepted (no audience verification existed)
   - FAIL

## Classification

**DEFECT_CONFIRMED** — Body-claimed identity trust boundary violation. Unsigned actor claims accepted as authoritative when loopback conditions met. This is a security vulnerability per FD-02 and COR-06.

## Resolution

See `GREEN_EVIDENCE.md` for fix details and post-fix test results.