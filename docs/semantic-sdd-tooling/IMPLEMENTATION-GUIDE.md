# IMPLEMENTATION GUIDE

## Extension loading

The extension is a TS file loaded by Pi (auto-discovery from project-local
`.pi/extensions/` after project trust, or explicit `-e`). It:
1. Resolves `STATE_DIR` (env `SEMANTIC_SDD_STATE_DIR`, default `/tmp/semantic-sdd`)
   and `SDD_ROOT` (env `SEMANTIC_SDD_ROOT`, else its own install dir).
2. On `session_start`, logs `[SDD] session_start: enforcement=... stateDir=... sddRoot=...`.
3. Registers tools: `sdd_admit`, `sdd_release`, `sdd_verify`, `sdd_gate_run`,
   `sdd_enforce_status`.
4. Intercepts `task_complete` before the pi-tasks reducer (`tool_call` hook),
   returning `{block:true, terminate:false}` on F45 denial.

## Model adapter (Pi-backed)

`PiBackedChatModel` implements the subset of LangChain BaseChatModel that Leafi
calls (`bindTools`, `invoke`). invoke() converts messages to a labeled prompt,
serializes bound tools into the system appendix (```tool_call``` convention),
and spawns `pi-bolt --print --model <id> --no-session --no-tools --no-context-files -p <prompt>`.
Pi's own stored credentials are used internally — no key extraction. Output is
parsed back into an AIMessageChunk-shaped object (content, tool_calls,
usage_metadata zeros). AbortSignal kills the child.

Test mode: when `SEMANTIC_SDD_TEST_TRANSPORT=deterministic`, the adapter uses the
in-process DeterministicTestTransport instead of spawning a subprocess. The
variable is unset by default — production code cannot silently activate it.

## DAG runner

Input: `--spec --manifest --dag --run-id --sha [--sdd-root]`. The DAG file is a
JSON **array** of task objects (`id`, `label`, `status`, `attempts`,
`max_attempts`, `prerequisites`, `checks:[{id}]`). Each check id must be
registered in the manifest `gates` map (`{argv, cwd, timeoutSeconds, expect}`).
Events append to `$STATE/runs/<runId>/events.jsonl`; final verdict is
`VERIFIED_COMPLETE` only when all tasks DONE and mandatory obligations
(AT01/AT02/I04/F45) are covered by a runtime-acceptance INDEX.

## Pre-transition guard

Before DONE: `$STATE/tasks/<task>/verification.json` must exist with
`verdict=EXPLICIT_PASS` and `assessor_identity != implementer_identity`
(`has_valid_verification`). Identity distinctness prevents self-certification.

## Zero-consumption testing

All acceptance tests run with the deterministic transport: no subprocess, no
network, no tokens. Tests assert transport env is set and no API keys are
injected. Component suite: `test-pi-adapter-zero-consumption.mjs` (27 checks);
config suite: `test-z01-z08-config.mjs`; reasoning suite:
`test-reasoning-effort-config.mjs` (RE-01..RE-08); runtime:
`test-z09-runtime-integration.mjs` (6 flows through MCP → Leafi → adapter).
