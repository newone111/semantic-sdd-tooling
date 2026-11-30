# T-450 New Relic Credential Exposure Audit (WR-18)

**Branch:** `fix/wiring-v2-1-atomic`
**Date:** 2026-11-12
**Gate:** G-SEC (source audit portion) · IC-18 source verification
**Classification:** `SOURCE_AUDIT_COMPLETE`

---

## 1. File Containing Literal License Key

| Path | Tracked in Git | Contains Literal Key |
|------|----------------|---------------------|
| `newrelic-infra.yml` (repo root) | ✅ Yes (`git ls-files`) | ✅ Line 1: `license_key: <REDACTED>` |
| `backups/migration-snapshot/newrelic-infra.yml` | ❌ No (untracked) | ✅ Line 1: `license_key: <REDACTED>` |

The key value follows the New Relic EU region pattern (`eu01xx...`). The actual value has been redacted from this report and was not printed during inspection.

## 2. Git History Summary

| Commit SHA | Message | Scope |
|------------|---------|-------|
| `c72d91bb` | `chore: initialize Arish-v5 from current Arish-v4 VM baseline` | Initial import — introduced `newrelic-infra.yml` with literal key |

No subsequent commits have modified this file. The credential has been present since repository creation and exists in every clone/fork derived from this history. **History rewrite would be required to fully purge the secret.**

## 3. Other Files Referencing NR Credentials

| File | Pattern | Tracked in Git | Notes |
|------|---------|----------------|-------|
| `.env` (line ~940) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No (.gitignore'd) | Local dev/prod env |
| `.env.dev` (line ~922) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No (.gitignore'd) | Dev environment |
| `.env.prod` (line ~926) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No (.gitignore'd) | Production environment |
| `.env.example` (line ~1034) | `# NEW_RELIC_LICENSE_KEY=eu01x3c121b42558...` | ✅ Yes | **Commented out but contains partial real key prefix** |
| `.env.postw3.bak` (line ~926) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No | Backup file |
| `.env.bak.1792968810` (line ~940) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No | Timestamped backup |
| `docker-compose.yml` (line ~120) | `NEW_RELIC_LICENSE_KEY=${NEW_RELIC_LICENSE_KEY}` | ✅ Yes | Env-var passthrough (no literal) |
| `api/newrelic.js` (lines 6, 10) | Reads `process.env.NEW_RELIC_LICENSE_KEY` | ✅ Yes | Code reference only (no literal) |
| `backups/migration-snapshot/.env` (line ~926) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No | Untracked backup |
| `backups/migration-snapshot/docker-compose.yml` (line ~124) | `NEW_RELIC_LICENSE_KEY=<REDACTED>` | ❌ No | Untracked backup with possible literal |

### Key Observations

- **`.env.example` is tracked and contains a commented-out line with what appears to be the real key prefix.** Even though commented, this leaks partial credential material into every clone.
- **Multiple `.env*.bak` files exist on disk** with full credentials. While not tracked, they pose local exposure risk and could be accidentally committed.
- **`docker-compose.yml` correctly uses variable substitution** — no literal key in tracked compose config.
- **`api/newrelic.js` reads from environment only** — no hardcoded credential in application code.

## 4. Secret Scanning Coverage Gap Assessment

### Current State

| Control | Status | Details |
|---------|--------|---------|
| `.gitleaks.toml` | ❌ **Not found** | No gitleaks configuration exists anywhere in the repository |
| `.trivyignore` | ❌ Not found | No Trivy secret scanning config |
| `trufflehog` config | ❌ Not found | No TruffleHog configuration |
| CI secret scanning | ❌ **None configured** | Searched all `.github/workflows/*.yml` — no gitleaks, trufflehog, or secret-scan job found |
| `.gitignore` NR patterns | ❌ **Absent** | No `newrelic`, `nr_license`, or `license_key` patterns in `.gitignore` |
| Pre-commit hooks | Not assessed | No `.pre-commit-config.yaml` found at repo root |

### Gap Summary

1. **No automated secret scanning exists** in CI or pre-commit. The literal key in `newrelic-infra.yml` was never caught because there is no scanner to catch it.
2. **`.gitignore` does not exclude NR-specific patterns**, relying only on generic `.env*` rules. The tracked `newrelic-infra.yml` bypasses env-file ignore rules entirely.
3. **`.env.example` contains a partial real key** — a common false-negative for scanners that skip comments, but still an information leak.
4. **Backup files (`.env*.bak`) are not gitignored** by specific pattern, only by accident of not being staged. A future `git add .` could commit them.
5. **History contains the full credential** — even after removal from HEAD, `git log -p` will reveal it. Only `git filter-repo` or BFG can purge.

### Risk Rating

| Dimension | Rating | Justification |
|-----------|--------|---------------|
| Exposure scope | **HIGH** | Key present in initial commit → all clones, forks, mirrors |
| Detection capability | **CRITICAL GAP** | No scanner configured; future leaks will also go undetected |
| Remediation complexity | **HIGH** | Requires history rewrite + credential rotation + scanner setup |

## 5. Dummy Fixture Added to Scanning Config

A `.gitleaks.toml` configuration has been created at the repository root with a **dummy test rule** that matches the New Relic EU license key pattern. This is a **source-only scaffolding change** — it does not modify any credential file and does not activate scanning (no CI job references it yet).

**File:** `.gitleaks.toml`
**Rule ID:** `newrelic-license-key`
**Pattern:** Matches strings starting with `eu01` followed by 30+ hex characters (New Relic EU license key format)
**Purpose:** Validates that gitleaks, once integrated into CI, would detect this class of credential.

> ⚠️ This config file alone does nothing. A CI workflow step (`gitleaks detect --config .gitleaks.toml`) must be added separately to activate scanning. That step is out of scope for this read-only audit.

## 6. Classification

```
SOURCE_AUDIT_COMPLETE
```

All read-only inspection objectives fulfilled. One source-only scaffolding file (`.gitleaks.toml` with dummy rule) created as explicitly authorized by task scope item #5. No credentials were modified, rotated, or accessed via external APIs.

## 7. Mandatory Notice

> **No credential rotation performed. SECRET_ROTATION authorization required for revocation/replacement.**

This audit did not rotate, revoke, or replace the New Relic license key. The exposed credential remains valid and present in repository history. Remediation requires:
1. Explicit `SECRET_ROTATION` authorization
2. Key rotation in New Relic console
3. Update all `.env*` files with new key
4. History rewrite (`git filter-repo`) to purge old key
5. CI integration of `.gitleaks.toml` to prevent recurrence

---

*Generated by worker agent for SPEC v2.1 T-450 / WR-18 / G-SEC / IC-18.*