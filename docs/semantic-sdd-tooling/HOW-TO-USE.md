# HOW TO USE

## Ordinary Pi/Pi-bolt development

Start pi-bolt normally from your repo root. The extension auto-loads via the
project-local link but enforcement stays INACTIVE unless enforcement markers
exist or `SEMANTIC_SDD_ENFORCE=1`. Non-SDD sessions are never blocked.

## Session setup (per shell)

```bash
source scripts/semantic-sdd-env.sh
```

Exports: `SEMANTIC_SDD_PROJECT_ROOT`, `SEMANTIC_SDD_ROOT`, `SEMANTIC_SDD_STATE_DIR`,
`SEMANTIC_SDD_LEAFI_ROOT`. It unsets `SEMANTIC_SDD_TEST_TRANSPORT` and never
activates enforcement by itself.

## Configuration (providers/models/reasoning)

Run from the consumer repo root. The operator selects providers and models —
nothing is hardcoded and no provider is selected on your behalf.

```bash
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs init
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs show
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs set leafi <provider> <model> --reasoning-effort high
node <tooling>/scripts/semantic-sdd/sdd-config-cli.mjs validate
```

Roles: `default`, `spec-authoring`, `implementation`, `verifier`, `leafi`, `diagnosis`.
Reasoning efforts (pi-bolt `--thinking` values): `off minimal low medium high xhigh max`.
See CONFIGURATION.md for inheritance and precedence.

## SPEC authoring

1. Author the SPEC, frozen gate manifest, and task DAG in your repo's docs.
2. Compute the spec digest and initialize enforcement for the run:
   ```bash
   bash "$SEMANTIC_SDD_ROOT/sddctl" init --spec <spec.md>
   ```
3. The extension's dispatch gate (F46) + completion gate (F45) engage automatically.

## Continuous autonomous execution

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" run \
  --spec <spec.md> --manifest <manifest.json> --dag <tasks.json> \
  --run-id <id> --sha $(git rev-parse HEAD)
```

The dag-runner loop performs: dispatch → frozen-manifest gate execution →
pre-transition verification guard → ledger audit → obligations check →
`VERIFIED_COMPLETE`. Monitor with:

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" status
tail -f "$SEMANTIC_SDD_STATE_DIR/runs/<run-id>/events.jsonl"
```

## Recovery

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" resume
```
Reclaims stale leases (dead PID) and reports corrupt state with actionable
remediation. See OPERATIONS.md.

## Optional semantic workflows (Leafi)

Use `scripts/semantic-sdd/adapter/leafi-launch.sh` from the tooling checkout
(Leafi vendor must be present; Node >= 22). Live inference requires separate
operator authorization — see ACCEPTANCE-AND-LIMITATIONS.md.

## Disabling

```bash
rm -f "$SEMANTIC_SDD_STATE_DIR/enforce"   # enforcement off; extension stays loaded but inert
```
See DEACTIVATION-AND-ROLLBACK.md for full rollback.
