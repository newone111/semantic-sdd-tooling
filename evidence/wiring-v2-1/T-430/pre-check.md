# T-430 Pre-Check Evidence

## Baseline
- Branch: fix/wiring-v2-1-atomic
- Commit: c9b5b7cb6146e22c5465e0c0eaf977144b131400
- File: api/server/jobs/compactionQueue.js (note: actual path is jobs/, not workers/)

## RED Finding: Silent Localhost Fallback
Line 10 of compactionQueue.js:
```js
const redisConnection = new Redis(process.env.REDIS_URL || 'redis://127.0.0.1:6380', {
```

### Hazard
- When REDIS_URL is unset, silently connects to 127.0.0.1:6380
- No warning, no error, no fail-closed behavior
- Production misconfiguration would silently use wrong Redis or fail with cryptic connection errors
- Port 6380 is non-standard (default Redis is 6379), suggesting legacy/dev-only config

## Required Fix
1. Require REDIS_URL env var; throw at startup if missing
2. Add ARISH_LOCAL_DEV_REDIS=true escape hatch for verified local dev only
3. Log effective Redis URL (redacted) at startup
4. Fail fast on malformed URL or DNS failure