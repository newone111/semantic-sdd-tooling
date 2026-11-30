# INSTALLATION

## Prerequisites

- Node.js >= 22 (Leafi 0.1.1 requires `engines: node >=22`; verified with v22.x)
- Python >= 3.12 (dag-runner.py, validate-packet.py)
- Pi-bolt >= 1.4.0 on PATH
- bash + flock (PROFILE_A admission serialization)
- No API keys required — provider auth is inherited from Pi `~/.pi/agent/`

## Permanent shared tooling checkout

The tooling is a detached git worktree of the Arish-v5 repository, pinned to the
accepted revision. This keeps source history and pinning without copying code.

```bash
git -C <arish-repo> worktree add --detach <tooling-path> 70678be5aefba3e41ea3b7c0b499d274adcdb880
```

Note: the branch `feature/semantic-sdd-integration` may already be checked out at
a development worktree; git refuses a same-branch duplicate, so pin by SHA
(detached) or use a separate clone.

## Third-party dependency (Leafi)

`vendor/pi-leafi` is gitignored in the tooling branch. Copy it from the
environment that has it (exclude caches/credentials):

```bash
rsync -a --exclude '.env*' --exclude 'node_modules/.cache' \
  <src-worktree>/vendor/pi-leafi <tooling-path>/vendor/
```

Verify: `package.json` identical to source; `dist/` present; version 0.1.1;
`engines.node >=22`.

## Consumer (project) integration

1. Create a machine-local pin file (ignored by git):
   ```
   <repo>/.semantic-sdd-local          # line 1: tooling path; line 2: pinned SHA
   ```
2. Run the consumer bootstrap (idempotent):
   ```bash
   ./scripts/semantic-sdd-bootstrap.sh
   ```
   It validates the tooling SHA, recreates the project-local extension link,
   creates the repo-isolated state dir, and copies the sanitized config example
   if no operator config exists yet.
3. Source the environment:
   ```bash
   source scripts/semantic-sdd-env.sh
   ```

## Verify installation

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" doctor --spec <spec.md>
# All adapter/gate scripts OK + leafi server OK expected.
# 'approval digest MISSING' is expected before your first sddctl init.
```

Project-local extension discovery check (no inference consumed — tool listing only):

```bash
SEMANTIC_SDD_TEST_TRANSPORT=deterministic timeout 15 pi-bolt --print --no-session -p 'list tools' \
  | grep -E '\[SDD\] session_start|sdd_admit'
```
