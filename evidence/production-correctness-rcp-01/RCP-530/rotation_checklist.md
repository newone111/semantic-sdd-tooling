# RCP-530: NR Credential Rotation Checklist

**Branch:** `fix/production-correctness-rcp-01`
**Date:** 2026-11-13
**Classification:** `BLOCKED_AUTHORITY`
**Authorization Required:** `SECRET_ROTATION`
**Source Assessment:** `evidence/production-correctness-rcp-01/RCP-530/exposure_assessment.json`
**Prior References:** `P60R_NR_ROTATION_PREP.md`, `RESTRICTED_OPERATIONS_MANIFEST.md §B`

> ⚠️ **NO ROTATION PERFORMED.** This checklist is a planning artifact only.
> Execution requires explicit `SECRET_ROTATION` authorization from the project owner.

---

## 1. Pre-Rotation Prerequisites

- [ ] Obtain explicit `SECRET_ROTATION` authorization from project owner
- [ ] Schedule maintenance window (infra agent restart + service restarts required)
- [ ] Notify all contributors that history rewrite will require re-clone
- [ ] Verify access to New Relic console for key generation
- [ ] Back up current `.env*` files locally before modification
- [ ] Confirm staging environment available for pre-production validation

---

## 2. Credential Generation

- [ ] Log into New Relic console → Manage Data → API Keys
- [ ] Generate new EU-region license key
- [ ] Record new key in secure secrets manager (NOT in repo)
- [ ] Do NOT revoke old key until all services updated and verified

---

## 3. File Updates (Require SECRET_ROTATION Authorization)

### 3.1 Tracked Files

| File | Action | Validation |
|------|--------|------------|
| `newrelic-infra.yml` | Replace literal `license_key:` value with env-var reference `${NRIA_LICENSE_KEY}` | Confirm infra agent supports env-var substitution; test in staging first |
| `.env.example` | Replace commented literal at line 1034 with placeholder `# NEW_RELIC_LICENSE_KEY=<your_license_key>` | Verify no functional impact; documentation-only change |

### 3.2 Untracked Runtime Files

| File | Action |
|------|--------|
| `.env` | Update `NEW_RELIC_LICENSE_KEY=` with new key value |
| `.env.dev` | Update `NEW_RELIC_LICENSE_KEY=` with new key value |
| `.env.prod` | Update `NEW_RELIC_LICENSE_KEY=` with new key value (if exists) |

### 3.3 Backup File Cleanup

| File | Action |
|------|--------|
| `.env.postw3.bak` | Delete or update with new key |
| `.env.bak.*` | Delete all timestamped backups |
| `backups/migration-snapshot/newrelic-infra.yml` | Delete or update |
| `backups/migration-snapshot/.env` | Delete or update |
| `backups/migration-snapshot/docker-compose.yml` | Inspect and clean if literal present |

---

## 4. Environment Variables Requiring Update

| Variable | Where Used | Update Required |
|----------|-----------|-----------------|
| `NEW_RELIC_LICENSE_KEY` | `.env`, `.env.dev`, `.env.prod`, `docker-compose.yml` (passthrough) | ✅ New key value |
| `NRIA_LICENSE_KEY` | `newrelic-infra.yml` (after conversion to env-var) | ✅ New key value |

> **Note:** `NEW_RELIC_APP_NAME`, `NEW_RELIC_LOG`, `NEW_RELIC_LOG_LEVEL`, `NEW_RELIC_AI_MONITORING_ENABLED`, and `NEW_RELIC_AI_RECORD_CONTENT_ENABLED` do NOT contain credentials and do not require rotation.

---

## 5. Services Requiring Restart

| Service | Restart Method | Reason |
|---------|---------------|--------|
| New Relic Infrastructure Agent | `systemctl restart newrelic-infra` or container restart | Picks up new `license_key` from `newrelic-infra.yml` |
| API Server (`api/`) | `docker compose restart api` or redeploy | Node.js process caches `process.env.NEW_RELIC_LICENSE_KEY` at startup |
| Any service with `NEW_RELIC_LICENSE_KEY` in compose env block | `docker compose up -d --no-deps <service>` | Env vars injected at container creation, not runtime |

---

## 6. Post-Rotation Verification Commands

```bash
# 1. Verify infra agent reports to NR with new key
# Check NR dashboard → Infrastructure → Hosts for recent data from this host
# Or check agent log:
journalctl -u newrelic-infra --since "5 minutes ago" | grep -i 'license\|error\|connect'

# 2. Verify API server APM data flowing under new key
# Check NR dashboard → APM → Arish-LibreChat-API for recent transactions
# Or check API container log:
docker logs arish-api --since 5m 2>&1 | grep -i 'newrelic\|license\|error'

# 3. Verify no authentication errors in service logs
docker compose logs --since 5m | grep -iE 'new.relic.*(error|fail|denied|invalid)'

# 4. Run gitleaks to confirm old key no longer in working tree
# (Requires gitleaks binary installed)
gitleaks detect --config .gitleaks.toml --no-git --verbose

# 5. Verify backup files deleted or updated
ls -la .env*.bak backups/migration-snapshot/*.yml backups/migration-snapshot/.env 2>/dev/null
# Expected: No such file or directory (or updated content)
```

---

## 7. Git History Rewrite (Post-Rotation)

> ⚠️ **DO NOT EXECUTE WITHOUT SECRET_ROTATION AUTHORIZATION.**
> Destructive operation requiring contributor coordination.

See `P60R_NR_ROTATION_PREP.md §4` for complete `git filter-repo` command templates.

Key steps:
1. Install `git-filter-repo`
2. Create fresh mirror clone
3. Execute `--replace-text` to purge old key from all commits
4. Force-push rewritten history to all remotes
5. Notify ALL contributors to re-clone (existing clones CANNOT pull safely)

---

## 8. CI Secret Scanning Activation (Post-Rotation)

1. Install `gitleaks` binary on development hosts and CI runners
2. Create `.github/workflows/secret-scan.yml` (template in `P60R_NR_ROTATION_PREP.md §6.2`)
3. Add pre-commit hook via `.pre-commit-config.yaml`
4. Run baseline scan to confirm clean state

---

## 9. Authorization Scope

### Authorized Under SECRET_ROTATION
- Generate/revoke NR license keys in NR console
- Modify `newrelic-infra.yml` and `.env.example`
- Update `.env`, `.env.dev`, `.env.prod`
- Delete/update backup files
- Execute `git filter-repo` history rewrite
- Restart NR infra agent and affected services
- Activate CI secret scanning

### Explicitly NOT Authorized
- Changes to non-NR credentials
- Architecture changes to `api/newrelic.js`
- Structural changes to `docker-compose.yml`
- Production deployment (requires separate deploy authorization)
- Keycloak realm modifications (requires `KEYCLOAK_REALM_WRITE`)

---

## 10. Mandatory Notice

> **NO CREDENTIAL ROTATION PERFORMED.**
> **NO GIT HISTORY REWRITE PERFORMED.**
> **NO SECRET VALUES PRINTED IN THIS DOCUMENT.**
> **CLASSIFICATION: BLOCKED_AUTHORITY — SECRET_ROTATION not granted.**

---

*Generated by worker agent for RCP-530 / SPEC v1.3 / fix/production-correctness-rcp-01.*
*Read-only inspection complete. No mutations performed.*