# Semantic SDD Tooling (standalone)

Extracted from the Arish-v5 tooling branch `tooling/release-70678be5`
(accepted revisions cc4c6200 / 3b292a1a, tag semantic-sdd-accepted/current).

Contents:
- scripts/semantic-sdd/   sddctl, dag-runner.py, adapters (gate-manifest, admission-gate, verification-guard, leafi-launch)
- integrations/pi-extension/   sdd-enforcement.ts, sdd-orchestrate.ts (sdd_orchestrate / sdd_monitor / sdd_dispatch_worker)
- docs/   operator docs
- evidence/   runtime-acceptance evidence + INDEX.json

See USERS_GUIDE.md for the operator guide.

Code review & conformance: see [docs/sdd-review.md](docs/sdd-review.md) — `/sdd review` or `sdd_review {action:"run"}`.
