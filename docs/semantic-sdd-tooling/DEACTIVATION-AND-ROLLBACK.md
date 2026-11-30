# DEACTIVATION AND ROLLBACK

## Disable enforcement only (extension stays loaded, inert)

```bash
rm -f "$SEMANTIC_SDD_STATE_DIR/enforce"
# or: unset SEMANTIC_SDD_ENFORCE
```
All evaluate* functions return null; non-SDD sessions are never blocked.

## Detach this consumer project only

```bash
rm <repo>/.pi/extensions/semantic-sdd     # project-local extension link
rm <repo>/.semantic-sdd-local             # machine pin
# Recreate later via: ./scripts/semantic-sdd-bootstrap.sh
```

## Revert the migration commit (consumer repo)

```bash
git revert <integration-commit>           # preserves tooling worktree + evidence
```

## Remove local state / config (safe after runs settle)

```bash
rm -rf <repo>/.semantic-sdd-state <repo>/.semantic-sdd-config.json
```

## Remove the permanent tooling checkout

Only when no consumer depends on it:

```bash
git -C <arish-repo> worktree remove <tooling-path>
```

Do NOT remove the original development worktree while its branch is checked out
or its vendor copy is the only one.

## Restore previous tooling revision

```bash
git -C <tooling-path> checkout <previous-pinned-sha>   # detached checkout
# update consumer pin (scripts/semantic-sdd-tooling.json + .semantic-sdd-local)
# re-run bootstrap
```

Prohibited rollback operations: `git reset --hard` on shared branches, `git clean`,
removal of durable evidence directories.
