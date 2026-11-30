# OPERATIONS RUNBOOK

## Status inspection

```bash
source scripts/semantic-sdd-env.sh
bash "$SEMANTIC_SDD_ROOT/sddctl" status
bash "$SEMANTIC_SDD_ROOT/sddctl" doctor --spec <spec.md>
```

## Lifecycle

```bash
# Start an enforcement-gated run
bash "$SEMANTIC_SDD_ROOT/sddctl" init --spec <spec.md>
bash "$SEMANTIC_SDD_ROOT/sddctl" admit --phase A --task <t> --run-id <r> --sha <sha>
bash "$SEMANTIC_SDD_ROOT/sddctl" run --spec … --manifest … --dag … --run-id … --sha …
bash "$SEMANTIC_SDD_ROOT/sddctl" verify --task <t> --sha <sha> …
bash "$SEMANTIC_SDD_ROOT/sddctl" release --task <t>
```

## Recovery after interruption / host restart

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" resume
```
- Dead PID → `STALE_LEASE_RECLAIMED` + lease removed; dispatch may proceed.
- Corrupt active.execution → `PHASE_STATE_UNVERIFIED` with a RECOVERY_ACTION
  message; state preserved (safe failure).
- Live worker over 2× expected duration → `DUPLICATE_OWNER` escalation.

## Advisory audit

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" audit --task <t> --sha <sha> \
  --assessor-record <f> --evidence <f>
```

## Evidence

Verification records: `$STATE/tasks/<id>/verification.json` (mode 0600).
Run events: `$STATE/runs/<runId>/events.jsonl`. Bound evidence under
`$STATE/evidence/`. Consumer acceptance evidence lives in the consumer repo
(e.g., `evidence/runtime-acceptance/INDEX.json` in the tooling repo).

## Rollback of a run

```bash
bash "$SEMANTIC_SDD_ROOT/sddctl" rollback …   # owned items only; evidence preserved
```

## Upgrade procedure

1. Update `pinned_sha` in the consumer's `scripts/semantic-sdd-tooling.json`.
2. `git -C <arish-repo> worktree add --detach <new-path> <new-sha>` (or update the
   existing checkout: `git fetch && git checkout <new-sha>`).
3. Re-run the consumer bootstrap; re-verify with doctor + tool-list discovery check.
