# ARCHITECTURE

## Components

| Component | Location | Purpose |
|-----------|----------|---------|
| Pi extension | `integrations/pi-extension/sdd-enforcement.ts` | Registers 5 SDD tools; session_start re-reads enforcement state; intercepts completion/dispatch tool calls |
| Policy engine | `integrations/pi-extension/sdd-policy.mjs` | F45 completion gate, F46 dispatch gate, worker-result/evidence validation, mandatory-obligations check |
| Supervisor CLI | `scripts/semantic-sdd/sddctl` | init/doctor/status/run/resume/audit/verify/rollback/providers |
| DAG runner | `scripts/semantic-sdd/adapter/dag-runner.py` | Continuous loop: dispatch → gates → pre-transition guard → ledger → obligations |
| Admission gate | `scripts/semantic-sdd/adapter/admission-gate.sh` | PROFILE_A single-slot flock admission; `active.execution` lease |
| Gate manifest | `scripts/semantic-sdd/adapter/gate-manifest.sh` | Frozen-manifest criterion execution (no arbitrary shell) |
| Verification guard | `scripts/semantic-sdd/adapter/verification-guard.sh` | Independent-verification evaluation (F45) |
| Config engine | `scripts/semantic-sdd/sdd-config.mjs` + CLI | Provider/model/reasoning discovery, inheritance, validation, persistence |
| Model adapter | `scripts/semantic-sdd/adapter/pi-model-adapter.mjs` | PiBackedChatModel: delegates inference to `pi-bolt --print` subprocess (no credential extraction) |
| Test transport | `scripts/semantic-sdd/adapter/deterministic-test-transport.mjs` | Zero-consumption inference boundary substitute (opt-in only) |
| Leafi bridge | `scripts/semantic-sdd/adapter/leafi-launch.sh` + `leafi-provider-bridge.cjs` | Optional Leafi workflow runtime |

## Ownership boundaries

- **Shared tooling** owns: read-only script tree (`SEMANTIC_SDD_ROOT`), generic
  enforcement, config engine, adapters, tests, evidence.
- **Consumer repo** owns: AGENTS.md governance, SPECs, DAGs, project-local state
  (`SEMANTIC_SDD_STATE_DIR`), evidence, activation/deactivation.
- sddctl passes its own script dir as `--sdd-root`; consumers cannot redirect
  tooling writes — all mutable state goes to STATE_DIR.

## State layout (per repo)

```
$SEMANTIC_SDD_STATE_DIR/
├── admission.lock            # flock target
├── active.execution          # single admitted execution record (JSON)
├── approved-spec.digest      # enforcement marker (with 'enforce' file)
├── enforce                   # enforcement activation marker
├── evidence/                 # bound evidence artifacts
├── runs/<runId>/             # ledger.json, events.jsonl, attempts.json
└── tasks/<taskId>/           # verification.json (0600), task evidence
```

## Enforcement design

- **F45 (completion):** blocks DONE without an independent verification record
  (`verdict=EXPLICIT_PASS`, assessor ≠ implementer, evidence digest matching a
  file, runId binding to the active execution). `forceWithReason` does not bypass.
- **F46 (dispatch):** blocks D1–D7 dispatch tools (including `pi -p`/`pi-bolt -p`
  via bash regex) without admission; ordinary bash allowed.
- Activation: `$STATE/enforce` + `approved-spec.digest`, or `SEMANTIC_SDD_ENFORCE=1`.
  Without markers both evaluators return null immediately — dormant.
- Layered defense documented in SPEC-RECONSTRUCTED-v3.md §5.1.1 (5 layers).
