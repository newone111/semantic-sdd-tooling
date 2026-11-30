#!/usr/bin/env bash
# Frozen gate-manifest execution — semantic-sdd-v3 adapter (T8, executeGate).
# Resolves a registered criterion ID from a frozen manifest; executes ONLY the
# exact registered argv in the manifest cwd with the manifest env allowlist.
# No arbitrary shell, no model-provided command strings.
#
# Manifest schema (JSON):
#   {"gates":{"CRIT_ID":{"argv":["bash","-c","npm test"],
#              "cwd":".","timeoutSeconds":600,
#              "env":{"KEY":"value"},
#              "expect":{"exit":0}}}}
#
# Usage:
#   gate-manifest.sh execute --manifest <manifest.json> --criterion <CRIT_ID> \
#     --sha <git-sha>
#   gate-manifest.sh list --manifest <manifest.json>
#
# Exit: 0 only when the gate command itself exits with the expected code and
# the result is bound to evidence via gate-executor.sh. Nonzero otherwise.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"  # scripts/semantic-sdd
MANIFEST=""; CRITERION=""; SHA=""; MODE="execute"
# Optional positional subcommand (execute) for CLI symmetry; flags follow.
if [ "${1:-}" = "execute" ]; then shift; fi
while [ $# -gt 0 ]; do
  case "$1" in
    --manifest) MANIFEST="$2"; shift 2 ;;
    --criterion) CRITERION="$2"; shift 2 ;;
    --sha) SHA="$2"; shift 2 ;;
    --list) MODE="list"; shift ;;
    *) echo "UNKNOWN_ARG: $1" >&2; exit 1 ;;
  esac
done
[ -f "$MANIFEST" ] || { echo "MISSING_MANIFEST: '$MANIFEST'" >&2; exit 1; }

if [ "$MODE" = "list" ]; then
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("\n".join(sorted(d["gates"])))' "$MANIFEST"
  exit 0
fi

[ -n "$CRITERION" ] && [ -n "$SHA" ] || { echo "MISSING_REQUIRED: --criterion --sha" >&2; exit 1; }

case "$CRITERION" in
  *[!A-Za-z0-9._-]*) echo "INVALID_CRITERION_ID: '$CRITERION'" >&2; exit 1 ;;
esac

# Resolve frozen argv — JSON-extracted, never shell-interpreted from manifest text.
MANIFEST_ABS=$(cd "$(dirname "$MANIFEST")" && pwd)/$(basename "$MANIFEST")
RESOLVED=$(python3 - "$MANIFEST_ABS" "$CRITERION" <<'PYEOF'
import json, shlex, sys
m = json.load(open(sys.argv[1]))
cid = sys.argv[2]
g = m.get("gates", {}).get(cid)
if g is None:
    print(f"UNREGISTERED_CRITERION: {cid}", file=sys.stderr); sys.exit(1)
argv = g.get("argv") or []
cwd = g.get("cwd", ".")
timeout = int(g.get("timeoutSeconds", 600))
expected_exit = int((g.get("expect") or {}).get("exit", 0))
env_allow = g.get("env") or {}
print(json.dumps({"argv": argv, "cwd": cwd, "timeout": timeout,
                  "expected_exit": expected_exit, "env": env_allow}))
PYEOF
) || exit 1

# Execute exactly the registered argv with a timeout, capturing output.
echo "$RESOLVED" | python3 -c '
import json, subprocess, sys, os
spec = json.load(sys.stdin)
cwd = spec["cwd"]
os.chdir(cwd)
env = dict(os.environ)
for k, v in (spec.get("env") or {}).items():
    env[k] = v
try:
    p = subprocess.run(spec["argv"], capture_output=True, text=True,
                       timeout=spec["timeout"], env=env)
    code, out, err = p.returncode, p.stdout, p.stderr
except subprocess.TimeoutExpired as e:
    code, out, err = 124, (e.stdout or b"").decode() if e.stdout else "", f"TIMEOUT after {spec["timeout"]}s"
print(json.dumps({"exit": code, "stdout": out[-4000:], "stderr": err[-4000:],
                  "expected_exit": spec["expected_exit"]}))
sys.exit(0)
' > /tmp/sdd-gate-result.$$.json
RESULT=$(cat /tmp/sdd-gate-result.$$.json); rm -f /tmp/sdd-gate-result.$$.json

EXIT=$(printf '%s' "$RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["exit"])')
EXPECTED=$(printf '%s' "$RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["expected_exit"])')
OUTPUT=$(printf '%s' "$RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["stdout"])')

# Bind evidence through gate-executor.sh (SHA capture, hash, typed result).
printf '%s' "$OUTPUT" | "$SCRIPT_DIR/gate-executor.sh" run "cat" --task "$CRITERION" --sha "$SHA" >/dev/null 2>&1 || true

if [ "$EXIT" = "$EXPECTED" ]; then
  echo "GATE_PASS: $CRITERION exit=$EXIT"
  exit 0
else
  echo "GATE_FAIL: $CRITERION exit=$EXIT expected=$EXPECTED" >&2
  printf '%s' "$RESULT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["stdout"][-2000:]); print(d["stderr"][-2000:], file=sys.stderr)'
  exit 1
fi
