# T-240 Pre-Check Baseline

## Date: 2026-11-12

## Findings

### Dashboard.tsx Route Inspection
- **Dual route confirmed**: `/d/evaluation-lab` (line 120) renders `<EvaluationLab />` WITHOUT `AdminRoute` wrapper.
- **Admin-gated route exists**: `/d/evaluation` (line ~138) renders `<EvaluationPage />` WITH `<AdminRoute>` wrapper.
- **Vulnerability**: Non-admin users can navigate directly to `/d/evaluation-lab` and access the EvaluationLab component without any UI-level authorization check.

### Backend memoryEngine.js Middleware
- Line 42: `router.use(requireJwtAuth);` — all routes require JWT.
- Line 43: `router.use(requireGlobalAdmin);` — all routes under `/api/memory-engine/*` require global admin role.
- **Backend is correctly gated**: All benchmark/embedding evaluation API calls are protected at the server level.

### Gap Analysis
- UI layer has an unprotected route (`/d/evaluation-lab`) that bypasses `AdminRoute`.
- Backend API is correctly protected — no backend changes needed.
- Fix scope: Remove unprotected route, add redirect for bookmark compatibility.

## Test Plan
1. Write test confirming non-admin access to `/d/evaluation-lab` is blocked after fix.
2. Verify redirect from `/d/evaluation-lab` → `/d/evaluation`.
3. Verify `/d/evaluation` remains admin-gated via AdminRoute.
4. Build client per AGENTS.md HARD RULE.