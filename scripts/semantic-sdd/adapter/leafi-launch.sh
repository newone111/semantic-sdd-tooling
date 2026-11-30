#!/usr/bin/env bash
# Controlled Leafi MCP launcher — semantic-sdd-v3 adapter (T2).
# Starts the pinned Leafi bridge over stdio with explicit environment allowlist
# and enforced concurrency caps. No inherited LEAFI_/LC_ values, no raw starts.
#
# Usage:
#   leafi-launch.sh [--data-dir <dir>] [--server <path>] [--print-caps] [--check]
#
# Provider binding (dynamic, no hardcoded provider/model):
#   If $SEMANTIC_SDD_STATE_DIR/leafi-provider.json exists (written by
#   `sddctl providers set`), the launcher preloads adapter/leafi-provider-bridge.cjs,
#   which points Leafi's wire slot at the configured base URL and injects the key
#   from the named env var. Without a binding, Leafi is left untouched.
#
# Env caps (read by Leafi runtime-config.js readInt(), runtime-verified F43):
#   MAX_PARALLEL_NODES=1 MCP_MAX_CONCURRENT_RUNS=1 MAX_NODE_ITERATIONS=3
#   MAX_RUN_STEPS=12 RUN_TIMEOUT_MS=300000 MODEL_CALL_TIMEOUT_MS=60000

set -euo pipefail

# ---------------------------------------------------------------------------
# Bridge lifecycle helpers (F43-B)
# ---------------------------------------------------------------------------
# The provider bridge is a Node preload (--require) that rewrites Leafi's
# provider slot at process start. It has no standalone daemon; "start" means
# exporting NODE_OPTIONS before exec, "stop" means unsetting it on cleanup,
# and "health-check" verifies the binding env is still coherent.

_BRIDGE_PID_FILE="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}/bridge-launch.pid"

start_bridge() {
  # Precondition: BRIDGE_ACTIVE=1 and SEMANTIC_SDD_LEAFI_PROVIDER already set
  # by the provider-binding block below. This function records the launch PID
  # and confirms NODE_OPTIONS contains the --require directive.
  if [ "$BRIDGE_ACTIVE" -ne 1 ]; then
    echo "BRIDGE_START_SKIP: no provider binding configured" >&2
    return 0
  fi
  case "${NODE_OPTIONS:-}" in
    *"--require $BRIDGE"*) ;;
    *)
      export NODE_OPTIONS="${NODE_OPTIONS:-} --require $BRIDGE"
      ;;
  esac
  mkdir -p "$(dirname "$_BRIDGE_PID_FILE")"
  printf '%s' "$$" > "$_BRIDGE_PID_FILE"
  echo "BRIDGE_STARTED: pid=$$ bridge=$BRIDGE"
}

stop_bridge() {
  # Cleanup hook: remove the PID marker and unset NODE_OPTIONS so any
  # subsequently spawned node process does not inherit the preload.
  if [ -f "$_BRIDGE_PID_FILE" ]; then
    rm -f "$_BRIDGE_PID_FILE"
  fi
  if [ -n "${NODE_OPTIONS:-}" ]; then
    # Strip only our --require entry; preserve unrelated flags.
    NODE_OPTIONS="$(printf '%s' "$NODE_OPTIONS" | sed "s| *--require $BRIDGE||g")"
    export NODE_OPTIONS
  fi
  echo "BRIDGE_STOPPED"
}

health_check_bridge() {
  # Verifies the bridge preload is still wired correctly for this process.
  # Since the bridge is a --require module (not a daemon), health = env intact.
  if [ "$BRIDGE_ACTIVE" -ne 1 ]; then
    echo "BRIDGE_HEALTH_NA: no binding active"
    return 0
  fi
  local rc=0
  # 1. NODE_OPTIONS must still contain our --require directive.
  case "${NODE_OPTIONS:-}" in
    *"--require $BRIDGE"*) ;;
    *) echo "BRIDGE_HEALTH_FAIL: NODE_OPTIONS missing --require" >&2; rc=1 ;;
  esac
  # 2. Provider binding JSON must still be exported.
  if [ -z "${SEMANTIC_SDD_LEAFI_PROVIDER:-}" ]; then
    echo "BRIDGE_HEALTH_FAIL: SEMANTIC_SDD_LEAFI_PROVIDER unset" >&2
    rc=1
  fi
  # 3. Bridge file must still exist on disk.
  if [ ! -f "$BRIDGE" ]; then
    echo "BRIDGE_HEALTH_FAIL: bridge file missing ($BRIDGE)" >&2
    rc=1
  fi
  if [ "$rc" -eq 0 ]; then
    echo "BRIDGE_HEALTH_OK"
  fi
  return "$rc"
}

trap stop_bridge EXIT INT TERM

# No hardcoded server path. Resolution order (first that applies):
#   1. LEAFI_SERVER — explicit path to the Leafi stdio server
#   2. SEMANTIC_SDD_LEAFI_ROOT — derive an existing server entry beneath it
# Otherwise this exits non-zero and asks the operator to supply one.
DATA_DIR="${SEMANTIC_SDD_LEAFI_DATA_DIR:-$HOME/.local/state/semantic-sdd/leafi}"
MODE="run"

resolve_server() {
  if [ -n "${LEAFI_SERVER:-}" ]; then
    [ -f "$LEAFI_SERVER" ] || { echo "LEAFI_SERVER_MISSING: $LEAFI_SERVER" >&2; return 1; }
    printf '%s' "$LEAFI_SERVER"; return 0
  fi
  local root="${SEMANTIC_SDD_LEAFI_ROOT:-}"
  [ -n "$root" ] || return 1
  local candidate
  for candidate in \
    "$root/pi-extension/dist/server.mjs" \
    "$root/hermes-plugin/dist/server.mjs" \
    "$root/dist/mcp/main.js" \
    "$root/dist/main.js"; do
    [ -f "$candidate" ] && { printf '%s' "$candidate"; return 0; }
  done
  return 1
}

if ! SERVER="$(resolve_server)"; then
  echo "LEAFI_SERVER_UNRESOLVED: set LEAFI_SERVER to the Leafi stdio server path, or SEMANTIC_SDD_LEAFI_ROOT to the Leafi checkout" >&2
  exit 78
fi

STATE_DIR="${SEMANTIC_SDD_STATE_DIR:-/tmp/semantic-sdd}"
PROVIDER_FILE="$STATE_DIR/leafi-provider.json"
BRIDGE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/leafi-provider-bridge.cjs"
# Resolve the Leafi checkout by walking up from the server until Leafi's own
# model-factory module is found. No path shape is assumed.
find_leafi_root() {
  local d
  d="$(cd "$(dirname "$1")" 2>/dev/null && pwd)" || return 1
  while [ "$d" != "/" ] && [ -n "$d" ]; do
    if [ -f "$d/dist/providers/model-factory.js" ]; then printf '%s' "$d"; return 0; fi
    d="$(dirname "$d")"
  done
  return 1
}
LEAFI_ROOT_GUESS="$(find_leafi_root "$SERVER" || true)"

while [ $# -gt 0 ]; do
  case "$1" in
    --data-dir) DATA_DIR="$2"; shift 2 ;;
    --server) SERVER="$2"; shift 2 ;;
    --check) MODE="check"; shift ;;
    --print-caps) MODE="caps"; shift ;;
    *) echo "UNKNOWN_ARG: $1" >&2; exit 1 ;;
  esac
done

if [ ! -f "$SERVER" ]; then
  echo "LEAFI_SERVER_MISSING: '$SERVER'" >&2
  exit 1
fi

# Explicit allowlist environment (F43/F47): caps are forwarded explicitly, not
# via AGENT_ENV_PASSTHROUGH inheritance — stock bridge drops unprefixed vars.
LEAFI_ENV=(
  "PATH=$PATH"
  "HOME=$DATA_DIR/home"
  "MAX_PARALLEL_NODES=1"
  "MCP_MAX_CONCURRENT_RUNS=1"
  "MAX_NODE_ITERATIONS=3"
  "MAX_RUN_STEPS=12"
  "RUN_TIMEOUT_MS=300000"
  "MODEL_CALL_TIMEOUT_MS=60000"
  "LEAFI_ALLOW_BASH=false"
  "LEAFI_ALLOW_WRITE=false"
  "LEAFI_ALLOW_WEB=false"
  "LEAFI_ALLOW_EMAIL=false"
  "LEAFI_ALLOW_MCP=false"
  "LEAFI_ALLOW_FLOW_PATHS=false"
)

mkdir -p "$DATA_DIR/home"

if [ "$MODE" = "caps" ]; then
  printf '%s
' "${LEAFI_ENV[@]}"
  exit 0
fi

# Build the runtime provider binding.
# The bridge reads Pi's credential store (~/.pi/agent/auth.json) directly and
# sets standard env vars (OPENAI_API_KEY, ANTHROPIC_API_KEY, etc.) that Leafi
# picks up via its own readEnv(). No Leafi internals are mutated.
#
# Override: set SEMANTIC_SDD_LEAFI_PROVIDER=<provider-name> to use a specific
# Pi provider instead of the defaultProvider from settings.json.
BRIDGE_ACTIVE=0
if [ -f "$BRIDGE" ] && [ -f "$HOME/.pi/agent/auth.json" ]; then
  BRIDGE_ACTIVE=1
  RESOLVED_ROOT="${SEMANTIC_SDD_LEAFI_ROOT:-$LEAFI_ROOT_GUESS}"
  if [ -z "$RESOLVED_ROOT" ]; then
    echo "LEAFI_ROOT_UNRESOLVED: set SEMANTIC_SDD_LEAFI_ROOT (no Leafi checkout found near $SERVER)" >&2
    exit 78
  fi
  export SEMANTIC_SDD_LEAFI_ROOT="$RESOLVED_ROOT"
  export NODE_OPTIONS="${NODE_OPTIONS:-} --require $BRIDGE"
fi

if [ "$MODE" = "check" ]; then
  # Verify server exists and caps environment would be applied; no process start.
  node --input-type=module -e "import('file://$SERVER').then(()=>console.log('SERVER_IMPORTABLE')).catch(e=>{console.error('SERVER_IMPORT_FAIL', e.message); process.exit(1)})"
  if [ "$BRIDGE_ACTIVE" -eq 1 ]; then
    PROVIDER_NAME="${SEMANTIC_SDD_LEAFI_PROVIDER:-$(python3 -c 'import json; print(json.load(open("'"$HOME"'/.pi/agent/settings.json")).get("defaultProvider","unknown"))' 2>/dev/null || echo unknown)}"
    echo "LEAFI_PROVIDER_BINDING: active (provider=$PROVIDER_NAME, pi-auth-bridge)"
  else
    echo "LEAFI_PROVIDER_BINDING: none (Leafi defaults)"
  fi
  echo "LEAFI_CHECK_OK: server=$SERVER data-dir=$DATA_DIR"
  exit 0
fi

# Activate bridge lifecycle before handing off to Leafi (F43-B).
start_bridge

# Controlled stdio start: explicit env, isolated HOME, dedicated data dir.
exec env -i "${LEAFI_ENV[@]}" node "$SERVER" --transport stdio --no-env --data-dir "$DATA_DIR"
