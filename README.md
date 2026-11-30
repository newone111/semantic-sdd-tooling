# Semantic SDD Tooling (standalone)

Extracted from the Arish-v5 tooling branch `tooling/release-70678be5`
(accepted revisions cc4c6200 / 3b292a1a, tag semantic-sdd-accepted/current).

Contents:
- scripts/semantic-sdd/   sddctl, dag-runner.py, adapters (gate-manifest, admission-gate, verification-guard, leafi-launch)
- integrations/pi-extension/   sdd-enforcement.ts, sdd-orchestrate.ts (sdd_orchestrate / sdd_monitor / sdd_dispatch_worker)
- docs/   operator docs
- evidence/   runtime-acceptance evidence + INDEX.json

See [docs/USERS_GUIDE.md](docs/USERS_GUIDE.md) for the operator guide.

Code review & conformance: see [docs/sdd-review.md](docs/sdd-review.md) — `/sdd review` or `sdd_review {action:"run"}`.

## Leafi vendor dependency

`sddctl doctor` requires a Leafi checkout at `vendor/pi-leafi` (resolved via
`SEMANTIC_SDD_LEAFI_ROOT`). Restore it by copying a pi-leafi checkout to
`vendor/pi-leafi` (see docs/semantic-sdd-tooling/INSTALLATION.md); vendor
installations are gitignored and never committed.
