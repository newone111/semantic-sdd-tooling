# T-440 Keycloak Issuer / TLS Policy Audit (WR-17)

**Branch:** `fix/wiring-v2-1-atomic`
**Date:** 2026-11-12
**Gate:** G-SEC (source audit portion) · IC-17 source verification
**Classification:** `SOURCE_AUDIT_COMPLETE`

---

## 1. Current `sslRequired` Setting

| Field | Value | Source |
|-------|-------|--------|
| `sslRequired` | `"none"` | `docker/keycloak/veqtoora-realm.json:12` |

Keycloak will accept tokens, authorization codes, and admin API calls over **plaintext HTTP**. No certificate or TLS enforcement is configured at the realm level.

## 2. Plaintext HTTP Token Minting Risk Assessment

### Docker / Runtime Configuration

| Variable | Value / Default | Source |
|----------|-----------------|--------|
| `KC_HTTP_ENABLED` | `'true'` | `docker-compose.yml:1424` |
| `KC_PROXY_HEADERS` | `xforwarded` | `docker-compose.yml:1425` |
| `KC_HOSTNAME` | `${KEYCLOAK_FRONTEND_URL:-}` (empty = derive from request host) | `docker-compose.yml:1432` |
| `KC_HTTPS_*` | **not set** | `docker-compose.yml` (absent) |
| Exposed port | `${KEYCLOAK_PORT:-8091}:8080` (container listens on 8080, plain HTTP) | `docker-compose.yml:1444` |

### Findings

- **Plaintext token minting is possible.** With `sslRequired: "none"` and `KC_HTTP_ENABLED=true`, any client that can reach port 8091 (or the internal Docker network on 8080) can obtain access tokens, refresh tokens, and admin credentials over unencrypted HTTP.
- **No HTTPS listener is configured.** There are no `KC_HTTPS_CERTIFICATE_FILE`, `KC_HTTPS_CERTIFICATE_KEY_FILE`, or `KC_HTTPS_TRUST_STORE_*` variables; TLS termination is expected entirely at an upstream reverse proxy (Nginx). If traffic reaches Keycloak without passing through that proxy, it is unencrypted end-to-end.
- **Backend Admin client uses `client-secret` authenticator** (`arish-backend-admin`, `publicClient: false`). The secret travels in POST bodies to `/realms/veqtoora/protocol/openid-connect/token`. Over plaintext HTTP this secret is exposed to network observers.
- **API `keycloakAdapter.js` defaults to `http://localhost:8080`** when `KEYCLOAK_URL` is unset (`api/services/identity/keycloakAdapter.js:13`). All Admin API calls (user creation, role assignment) use this base URL with no TLS verification override — safe only because it targets the loopback/Docker-internal endpoint, but confirms there is no application-level TLS enforcement.
- **OIDC strategy explicitly supports insecure HTTP discovery.** `api/strategies/openidStrategy.js:803-870` detects `http://` discovery URLs, manually fetches `.well-known/openid-configuration`, calls `client.allowInsecureRequests()`, and logs `"Using manual HTTP OIDC configuration (insecure)"`. This is intentional for local/dev but means the runtime *will* accept and validate tokens issued over plaintext if configured that way.
- **No `NODE_TLS_REJECT_UNAUTHORIZED` or OIDC-specific TLS bypass** was found outside LDAP (`ldapStrategy.js`) and email (`sendEmail.js`). The OIDC path relies solely on `allowInsecureRequests()` scoped to the openid-client Configuration instance.

### Risk Summary

| Risk | Severity | Notes |
|------|----------|-------|
| Token interception on internal network | Medium | Mitigated by Docker network isolation; elevated if host-network mode or port forwarding is misconfigured |
| Client secret exposure (`arish-backend-admin`) | High | Secret sent in POST body over HTTP between API container and Keycloak; safe only on isolated Docker bridge |
| Browser→Keycloak without TLS | Critical | Depends entirely on Nginx enforcing HTTPS externally; Keycloak itself does not enforce |
| Issuer claim mismatch in split-endpoint mode | Low | Addressed by explicit rewrite logic in `openidStrategy.js`; issuer left as KC reports it |

## 3. Issuer URL Consistency Check

### Architecture (Single-Login Option A)

The system implements a **split-endpoint** pattern documented in `openidStrategy.js:821-860`:

| Endpoint Type | Target | Rationale |
|---------------|--------|-----------|
| `authorization_endpoint` | Public origin + `/keycloak/<realm>` | Browser must reach KC login via Nginx reverse proxy |
| `token_endpoint`, `userinfo_endpoint`, `jwks_uri` | Internal Docker DNS (`http://arish_keycloak:8080/...`) | Avoids TLS hairpin through edge; API calls KC directly |
| `issuer` (`iss` claim) | As reported by Keycloak metadata (pinned public URL) | Must match `OPENID_ISSUER` for token validation |

### Cross-Service References

| Service | Config Variable | Default / Pattern | TLS Validation |
|---------|----------------|-------------------|----------------|
| API OIDC Strategy | `OPENID_ISSUER`, `OPENID_DISCOVERY_URL` | Env-driven; supports `http://` with `allowInsecureRequests()` | Explicit opt-in for HTTP; HTTPS enforced by openid-client v6+ otherwise |
| API Keycloak Adapter | `KEYCLOAK_URL` | `http://localhost:8080` | None (Docker-internal assumed) |
| Frontend (`client/src`) | Redirects to `/oauth/openid` | Proxied through Nginx | Depends on Nginx TLS config |
| RAG Service | No Keycloak/OIDC references found | N/A | N/A |
| Flarum Community SSO | Validates OIDC tokens against Keycloak | Uses same issuer | Inherits API validation |

### Consistency Verdict

- **Issuer URL is consistent** across services when `KEYCLOAK_FRONTEND_URL` and `OPENID_ISSUER` are set to the same public origin. The split-endpoint rewrite preserves the original metadata issuer for `iss` claim matching while routing server-side calls internally.
- **Risk of inconsistency** exists if `KEYCLOAK_FRONTEND_URL` is empty (defaults to request-derived host) while `OPENID_ISSUER` is hardcoded to a different value. In that case, Keycloak mints tokens with one issuer and the API validates against another → token rejection. This is a deployment-time configuration risk, not a code defect.
- **Redirect URIs in realm JSON** use `${ARISH_PUBLIC_URL:http://localhost:3000}` placeholder syntax (Keycloak-native, not shell). These resolve correctly only when `ARISH_PUBLIC_URL` is set in the Keycloak container environment (`docker-compose.yml:1436`).

## 4. Classification

```
SOURCE_AUDIT_COMPLETE
```

All read-only inspection objectives have been fulfilled. No runtime changes were made or attempted.

## 5. Mandatory Notice

> **No realm mutation performed. KEYCLOAK_REALM_WRITE authorization required for any config change.**

This audit did not modify `veqtoora-realm.json`, `docker-compose.yml`, environment variables, running containers, or any credential store. Any remediation (e.g., setting `sslRequired: "external"`, enabling `KC_HTTPS_*`, rotating client secrets) requires explicit `KEYCLOAK_REALM_WRITE` authorization and should be executed as a separate controlled task.

---

*Generated by worker agent for SPEC v2.1 T-440 / WR-17 / G-SEC / IC-17.*