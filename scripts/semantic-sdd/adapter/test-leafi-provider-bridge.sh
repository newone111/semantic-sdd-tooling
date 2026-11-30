#!/usr/bin/env bash
# Test suite for leafi-provider-bridge.cjs
# Verifies that the bridge correctly reads Pi credentials and sets env vars.
set -euo pipefail

BRIDGE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/leafi-provider-bridge.cjs"
TMPDIR_BASE=$(mktemp -d)
trap 'rm -rf "$TMPDIR_BASE"' EXIT

PASS=0
FAIL=0

run_test() {
  local name="$1"
  shift
  echo "--- TEST: $name ---"
  if "$@"; then
    echo "PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "FAIL: $name"
    FAIL=$((FAIL + 1))
  fi
  echo ""
}

# Helper: create a fake HOME with auth.json, settings.json, models.json
setup_fake_home() {
  local dir="$1"
  mkdir -p "$dir/.pi/agent"
}

# -----------------------------------------------------------------------
# Test A: ghostcli key → ANTHROPIC_API_KEY is set
# -----------------------------------------------------------------------
test_ghostcli_anthropic() {
  local fake_home="$TMPDIR_BASE/test_a"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"ghostcli": {"type": "api_key", "key": "gcli_test_key_12345"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "ghostcli", "defaultModel": "claude-opus-5-5"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {}}
EOF

  # Run bridge in a subprocess with overridden HOME
  local output
  output=$(HOME="$fake_home" node -e "
    // Override os.homedir to use our fake home
    const os = require('os');
    const origHomedir = os.homedir;
    os.homedir = () => '$fake_home';
    // Clear any existing env vars
    delete process.env.ANTHROPIC_API_KEY;
    delete process.env.OPENAI_API_KEY;
    delete process.env.GOOGLE_API_KEY;
    delete process.env.OPENROUTER_API_KEY;
    delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
    // Load the bridge (it runs main() on require)
    require('$BRIDGE');
    // Print the resulting env vars as JSON
    console.log(JSON.stringify({
      ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
      OPENAI_API_KEY: process.env.OPENAI_API_KEY || '',
      GOOGLE_API_KEY: process.env.GOOGLE_API_KEY || '',
      OPENROUTER_API_KEY: process.env.OPENROUTER_API_KEY || '',
    }));
  " 2>/dev/null)

  local anthropic_key
  anthropic_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_API_KEY",""))')
  
  if [ "$anthropic_key" = "gcli_test_key_12345" ]; then
    return 0
  else
    echo "  Expected ANTHROPIC_API_KEY=gcli_test_key_12345, got: $anthropic_key"
    echo "  Full output: $output"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Test B: openrouter key → OPENROUTER_API_KEY is set
# -----------------------------------------------------------------------
test_openrouter() {
  local fake_home="$TMPDIR_BASE/test_b"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"openrouter": {"type": "api_key", "key": "sk-or-test-key-67890"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "openrouter", "defaultModel": "some-model"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {}}
EOF

  local output
  output=$(HOME="$fake_home" node -e "
    const os = require('os');
    os.homedir = () => '$fake_home';
    delete process.env.ANTHROPIC_API_KEY;
    delete process.env.OPENAI_API_KEY;
    delete process.env.GOOGLE_API_KEY;
    delete process.env.OPENROUTER_API_KEY;
    delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
    require('$BRIDGE');
    console.log(JSON.stringify({
      ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
      OPENAI_API_KEY: process.env.OPENAI_API_KEY || '',
      GOOGLE_API_KEY: process.env.GOOGLE_API_KEY || '',
      OPENROUTER_API_KEY: process.env.OPENROUTER_API_KEY || '',
    }));
  " 2>/dev/null)

  local or_key
  or_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("OPENROUTER_API_KEY",""))')
  
  if [ "$or_key" = "sk-or-test-key-67890" ]; then
    return 0
  else
    echo "  Expected OPENROUTER_API_KEY=sk-or-test-key-67890, got: $or_key"
    echo "  Full output: $output"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Test C: no matching key → exits with error
# -----------------------------------------------------------------------
test_missing_key() {
  local fake_home="$TMPDIR_BASE/test_c"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"some-other-provider": {"type": "api_key", "key": "xxx"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "nonexistent", "defaultModel": "m"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {}}
EOF

  local stderr_output
  stderr_output=$(HOME="$fake_home" node -e "
    const os = require('os');
    os.homedir = () => '$fake_home';
    delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
    require('$BRIDGE');
  " 2>&1 || true)

  if echo "$stderr_output" | grep -q 'no API key found for provider "nonexistent"'; then
    return 0
  else
    echo "  Expected error about missing key for 'nonexistent', got: $stderr_output"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Test D: custom baseUrl from models.json → _BASE_URL env var is set
# -----------------------------------------------------------------------
test_custom_base_url() {
  local fake_home="$TMPDIR_BASE/test_d"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"commandcode": {"type": "api_key", "key": "cc_test_key_abc"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "commandcode", "defaultModel": "claude-sonnet-5"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {"commandcode": {"name": "Command Code", "baseUrl": "https://api.commandcode.ai/provider/v1", "api": "commandcode-custom", "models": []}}}
EOF

  local output
  output=$(HOME="$fake_home" node -e "
    const os = require('os');
    os.homedir = () => '$fake_home';
    delete process.env.ANTHROPIC_API_KEY;
    delete process.env.ANTHROPIC_BASE_URL;
    delete process.env.OPENAI_API_KEY;
    delete process.env.GOOGLE_API_KEY;
    delete process.env.OPENROUTER_API_KEY;
    delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
    require('$BRIDGE');
    console.log(JSON.stringify({
      ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
      ANTHROPIC_BASE_URL: process.env.ANTHROPIC_BASE_URL || '',
    }));
  " 2>/dev/null)

  local base_url
  base_url=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_BASE_URL",""))')
  local api_key
  api_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_API_KEY",""))')
  
  if [ "$base_url" = "https://api.commandcode.ai/provider/v1" ] && [ "$api_key" = "cc_test_key_abc" ]; then
    return 0
  else
    echo "  Expected ANTHROPIC_BASE_URL=https://api.commandcode.ai/provider/v1, got: $base_url"
    echo "  Expected ANTHROPIC_API_KEY=cc_test_key_abc, got: $api_key"
    echo "  Full output: $output"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Test E: SEMANTIC_SDD_LEAFI_PROVIDER override takes precedence
# -----------------------------------------------------------------------
test_env_override() {
  local fake_home="$TMPDIR_BASE/test_e"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"ghostcli": {"type": "api_key", "key": "gcli_default"}, "google": {"type": "api_key", "key": "google_override_key"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "ghostcli", "defaultModel": "claude-opus-5-5"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {}}
EOF

  local output
  output=$(HOME="$fake_home" SEMANTIC_SDD_LEAFI_PROVIDER=google node -e "
    const os = require('os');
    os.homedir = () => '$fake_home';
    delete process.env.ANTHROPIC_API_KEY;
    delete process.env.OPENAI_API_KEY;
    delete process.env.GOOGLE_API_KEY;
    delete process.env.OPENROUTER_API_KEY;
    require('$BRIDGE');
    console.log(JSON.stringify({
      GOOGLE_API_KEY: process.env.GOOGLE_API_KEY || '',
      ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
    }));
  " 2>/dev/null)

  local google_key
  google_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("GOOGLE_API_KEY",""))')
  local anthropic_key
  anthropic_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_API_KEY",""))')
  
  if [ "$google_key" = "google_override_key" ] && [ -z "$anthropic_key" ]; then
    return 0
  else
    echo "  Expected GOOGLE_API_KEY=google_override_key (override), ANTHROPIC_API_KEY empty"
    echo "  Got GOOGLE=$google_key ANTHROPIC=$anthropic_key"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Test F: ghostcli static base URL → ANTHROPIC_BASE_URL is set from STATIC_BASE_URLS
# -----------------------------------------------------------------------
test_ghostcli_static_base_url() {
  local fake_home="$TMPDIR_BASE/test_f"
  setup_fake_home "$fake_home"
  cat > "$fake_home/.pi/agent/auth.json" <<'EOF'
{"ghostcli": {"type": "api_key", "key": "gcli_static_test"}}
EOF
  cat > "$fake_home/.pi/agent/settings.json" <<'EOF'
{"defaultProvider": "ghostcli", "defaultModel": "claude-opus-5-5"}
EOF
  cat > "$fake_home/.pi/agent/models.json" <<'EOF'
{"providers": {}}
EOF

  local output
  output=$(HOME="$fake_home" node -e "
    const os = require('os');
    os.homedir = () => '$fake_home';
    delete process.env.ANTHROPIC_API_KEY;
    delete process.env.ANTHROPIC_BASE_URL;
    delete process.env.OPENAI_API_KEY;
    delete process.env.GOOGLE_API_KEY;
    delete process.env.OPENROUTER_API_KEY;
    delete process.env.SEMANTIC_SDD_LEAFI_PROVIDER;
    require('$BRIDGE');
    console.log(JSON.stringify({
      ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
      ANTHROPIC_BASE_URL: process.env.ANTHROPIC_BASE_URL || '',
    }));
  " 2>/dev/null)

  local base_url
  base_url=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_BASE_URL",""))')
  local api_key
  api_key=$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("ANTHROPIC_API_KEY",""))')
  
  if [ "$base_url" = "https://ghostcli.cloud" ] && [ "$api_key" = "gcli_static_test" ]; then
    return 0
  else
    echo "  Expected ANTHROPIC_BASE_URL=https://ghostcli.cloud, got: $base_url"
    echo "  Expected ANTHROPIC_API_KEY=gcli_static_test, got: $api_key"
    echo "  Full output: $output"
    return 1
  fi
}

# -----------------------------------------------------------------------
# Run all tests
# -----------------------------------------------------------------------
echo "=== leafi-provider-bridge test suite ==="
echo ""

run_test "A: ghostcli → ANTHROPIC_API_KEY" test_ghostcli_anthropic
run_test "B: openrouter → OPENROUTER_API_KEY" test_openrouter
run_test "C: missing key → error exit" test_missing_key
run_test "D: custom baseUrl → _BASE_URL env" test_custom_base_url
run_test "E: SEMANTIC_SDD_LEAFI_PROVIDER override" test_env_override
run_test "F: ghostcli static baseUrl → ANTHROPIC_BASE_URL" test_ghostcli_static_base_url

echo "=== Results: $PASS passed, $FAIL failed ==="
if [ "$FAIL" -gt 0 ]; then
  exit 1
fi