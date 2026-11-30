# CONFIGURATION

## Where configuration lives

| Layer | Path | Tracked? |
|-------|------|----------|
| Pi global | `~/.pi/agent/settings.json`, `~/.pi/agent/auth.json` | No (Pi-managed) |
| Project config | `<repo>/.semantic-sdd-config.json` | No (machine-local; sanitized example tracked) |
| Local pin | `<repo>/.semantic-sdd-local` | No (tooling path + SHA) |
| Env overrides | `SEMANTIC_SDD_<ROLE>_PROVIDER` / `_MODEL` / `_REASONING_EFFORT` | — |

## Precedence (role resolution)

role env override → project config → default role config →
Pi `~/.pi/agent/settings.json` defaults → provider default.

Unsupported values are rejected explicitly — there is no silent fallback
(verified by Z18 and RE-03 tests).

## Reasoning effort

Values come from the actual Pi mechanism (`pi-bolt --thinking`):
`off, minimal, low, medium, high, xhigh, max`. The adapter passes the resolved
value to the pi-bolt subprocess; `bindTools()` preserves it. Supported values
are validated at config load; invalid values throw with the supported list.

## Persistence

Non-secret config persists in `.semantic-sdd-config.json` (created by
`sdd-config-cli init` or the bootstrap). Credentials are never stored here —
Pi's `~/.pi/agent/` auth remains the single authority (no second credential
store).

## Effective inspection

```bash
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs show
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs validate
```

Changing configuration never requires source edits (Z17).
