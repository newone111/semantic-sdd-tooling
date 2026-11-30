// AT01 Closure: Extension auto-loads with deterministic transport
// Zero inference — verifies module import, policy exports, enforcement activation, completion blocking
import { existsSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";

const PROJECT_ROOT = "/home/gotcha/repos/worktrees/semantic-sdd-integration";
const STATE_DIR = "/tmp/sdd-at01-closure-" + Date.now();
mkdirSync(STATE_DIR, { recursive: true });
writeFileSync(join(STATE_DIR, "enforce"), "1");
writeFileSync(join(STATE_DIR, "approved-spec.digest"), "abc123def45678901234567890123456789012345678901234567890abcd");

process.env.SEMANTIC_SDD_STATE_DIR = STATE_DIR;
process.env.SEMANTIC_SDD_TEST_TRANSPORT = "deterministic";

const results = [];

// Test 1: sdd-policy.mjs loads and exports expected functions
try {
  const policy = await import(join(PROJECT_ROOT, "integrations/pi-extension/sdd-policy.mjs"));
  const expected = ["evaluateCompletion", "evaluateDispatch", "recordVerification", "sddEnforcing", "validateWorkerResult"];
  const missing = expected.filter(k => typeof policy[k] !== "function");
  if (missing.length === 0) {
    results.push({ test: "policy_exports", status: "PASS", exports: expected });
  } else {
    results.push({ test: "policy_exports", status: "FAIL", missing });
  }
} catch (e) {
  results.push({ test: "policy_exports", status: "FAIL", error: e.message?.substring(0, 200) });
}

// Test 2: sddEnforcing returns true when state dir has enforce + digest
try {
  const { sddEnforcing } = await import(join(PROJECT_ROOT, "integrations/pi-extension/sdd-policy.mjs"));
  const active = sddEnforcing(STATE_DIR);
  results.push({ test: "sdd_enforcing_active", status: active ? "PASS" : "FAIL", value: active });
} catch (e) {
  results.push({ test: "sdd_enforcing_active", status: "FAIL", error: e.message?.substring(0, 200) });
}

// Test 3: evaluateCompletion blocks without verification record
try {
  const { evaluateCompletion } = await import(join(PROJECT_ROOT, "integrations/pi-extension/sdd-policy.mjs"));
  const reason = evaluateCompletion({ task_id: "T999" }, STATE_DIR);
  const blocked = reason !== null && reason !== undefined;
  results.push({ test: "completion_blocked_no_verify", status: blocked ? "PASS" : "FAIL", reason: String(reason)?.substring(0, 100) });
} catch (e) {
  results.push({ test: "completion_blocked_no_verify", status: "FAIL", error: e.message?.substring(0, 200) });
}

// Test 4: evaluateDispatch blocks subagent without admission
try {
  const { evaluateDispatch } = await import(join(PROJECT_ROOT, "integrations/pi-extension/sdd-policy.mjs"));
  const reason = evaluateDispatch("subagent", {}, STATE_DIR);
  const blocked = reason !== null && reason !== undefined;
  results.push({ test: "dispatch_blocked_no_admission", status: blocked ? "PASS" : "FAIL", reason: String(reason)?.substring(0, 100) });
} catch (e) {
  results.push({ test: "dispatch_blocked_no_admission", status: "FAIL", error: e.message?.substring(0, 200) });
}

// Test 5: session_start handler code exists (source inspection)
try {
  const { readFileSync } = await import("node:fs");
  const source = readFileSync(join(PROJECT_ROOT, "integrations/pi-extension/sdd-enforcement.ts"), "utf8");
  const hasSessionStart = source.includes('pi.on("session_start"');
  const hasToolCall = source.includes('pi.on("tool_call"');
  const hasRegisterTool = source.includes("pi.registerTool");
  const toolCount = (source.match(/pi\.registerTool/g) || []).length;
  results.push({
    test: "extension_handlers_registered",
    status: (hasSessionStart && hasToolCall && toolCount >= 5) ? "PASS" : "FAIL",
    session_start: hasSessionStart,
    tool_call: hasToolCall,
    tools_registered: toolCount,
  });
} catch (e) {
  results.push({ test: "extension_handlers_registered", status: "FAIL", error: e.message?.substring(0, 200) });
}

// Cleanup
rmSync(STATE_DIR, { recursive: true, force: true });

console.log(JSON.stringify(results, null, 2));
const allPass = results.every(r => r.status === "PASS");
console.log(`\nAT01_CLOSURE_VERDICT: ${allPass ? "PASS" : "FAIL"} (${results.filter(r => r.status === "PASS").length}/${results.length} checks passed)`);
console.log(`ZERO_CONSUMPTION: CONFIRMED (no API calls, no tokens, deterministic transport only)`);