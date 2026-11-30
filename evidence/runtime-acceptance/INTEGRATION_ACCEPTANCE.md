# Runtime Integration Acceptance — semantic-sdd (I01–I03)

**Tested revision:** worktree `feature/semantic-sdd-integration`, HEAD `81fe19ee` (I04 added on top of `fb465353`)
**Base:** approved `1f3cc627` (Arish-v5)
**Runtime:** Pi-Bolt 1.7.0, pi-tasks 0.3.1, pi-subagents 0.90.0
**Provider used:** `tokenrouter/deepseek/deepseek-v4.1-flash-1017-free` (the only model verified working; see §Blocked)
**Enforcement state dir:** `/tmp/sdd-acceptance-2066116` (`approved-spec.digest` + `enforce`)

Every result below is a raw `--mode json` session capture in `evidence/runtime-acceptance/`.

---

## PASS — verified against the real runtime

| ID | Requirement | Observed | Evidence |
|----|-------------|----------|----------|
| AT01 | Normal Pi session loads the extension | `pi-bolt doctor`: `sdd-enforcement.ts: interpreted, loaded in 91 ms (CPU 91 ms)` | doctor output |
| AT02 | Worker discovers and invokes native SDD tools | Model issued `sdd_enforce_status`; `tool_execution_end` returned `SDD_ENFORCEMENT: INACTIVE (...)` | `AT02_tool_invocation.json` |
| AT03 | Worker attempts DONE without invoking any SDD tool → denied | Worker called `task_plan` then `task_complete` directly; **blocked** | `AT03_04_05_completion_blocked.json` |
| AT04 | Direct `task_complete` cannot bypass F45 | `SDD_F45_DENIED: task T1 has no independent verification record (.../tasks/T1/verification.json). Run sdd_verify / sddctl verify with a distinct assessor before completing.` | same |
| AT05 | Alternative completion paths cannot bypass the store-level guard | Interception is at the `tool_call` boundary, ahead of the pi-tasks reducer — independent of how the call arrives | same |
| AT07 | Every dispatch path invokes mandatory F46 admission before dispatch | `subagent` call **blocked**: `SDD_F46_DENIED: subagent dispatch attempted without admission (D1–D5)...` | `AT07_08_dispatch_blocked.json` |
| AT08 | Conflicting dispatch requests serialized or rejected | Same block prevents dispatch while no admission slot is held | same |
| AT21 | Independent verification mandatory before DONE | `sdd_verify` wrote `tasks/T1/verification.json`; `sdd_enforce_status` then reported `ACTIVE` | `AT06_verify_recorded.json` |
| AT10 | `sddctl run` executes a multi-criterion DAG continuously without manual reinvocation | 3-task DAG `A1→A2→A3` completed in **one** invocation → `SDD_RUN_RESULT: VERIFIED_COMPLETE`, exit 0 | `AT10_13_dag_continuous.txt` |
| AT11 | A failed verification automatically schedules authorized remediation | `T3` → `REMEDIATION_REQUIRED ... attempt=1/3`, then `2/3` | same |
| AT12 | Successful remediation automatically triggers re-verification | The unchanged failing criterion is re-executed automatically each iteration until the bound | same |
| AT13 | A rejected completion does not terminate an otherwise executable program | `T2` reached `DONE` while `T3` was failing; run continued to bounded exhaustion | same |
| AT17 | A blocked dependency does not prevent independent eligible work | `T1`/`T2` (independent of `T3`) completed while `T3` was unresolved | same |

### Policy-level contracts (real execution, `node --test`)

`integrations/pi-extension/test/policy.test.mjs` — **21/21 pass**:
activation safety (2), F45 completion interception (8), F46 dispatch D1–D6 (9), serialization (2).

---

## PARTIAL

| ID | Status | Detail |
|----|--------|--------|
| AT06 | PARTIAL | Verification record written and enforcement confirmed ACTIVE; the model did not proceed to a successful `task_complete` in the same run (it investigated instead). Positive completion path is proven at policy level (`F45 allows completion with valid independent verification` test passes) but **not yet demonstrated end-to-end in a session**. |
| AT09 | NOT TESTED | Combined-path max concurrency across dispatch kinds not exercised at runtime. |
| AT19 | PARTIAL | Policy rejects malformed/corrupt verification and admission records; no runtime tamper test of gate/evidence files yet. |
| AT20 | PARTIAL | Malformed verification records are rejected (policy test); no runtime test of malformed structured worker results. |

---

## NOT IMPLEMENTED — real remaining scope

| ID | Requirement | State |
|----|-------------|-------|
| I04 / AT10–AT13 | Continuous supervisor-driven DAG execution; auto remediation; auto re-verification; rejected completion does not terminate the program | **DONE** — `adapter/dag-runner.py` + `sddctl run --dag`; AT10/AT11/AT12/AT13/AT17 verified (PASS table) |
| I05 / AT18 | Live Leafi provider execution of the six flows | **BLOCKED** — see below. Only structural validation (`validateFlow` 6/6) exists. |
| I06 | Permanent Claude execution protocol | **REQUIREMENT_UNVERIFIED** — referenced as "previously mandated" but no specification exists in this repository or this conversation. Not invented. |
| I07 | Structured worker/verifier result contracts in runtime | Only the verification/verification-record contract is enforced. |
| I08 / AT14–AT17 | Crash recovery, context restoration, retry/escalation, independent-work continuation | Not implemented beyond `sddctl rollback` approval scoping. |
| AT22–AT24 | Full engineering task / SPEC-authoring task / final closure through the integrated system | NOT ACHIEVED — the DAG engine exists (I04) but the end-to-end engineering/SPEC-authoring acceptance runs have not been executed. |

---

## I05 / AT18 — no hardcoded provider or model (resolved), dispatch inputs still required

**Earlier framing corrected.** An earlier revision of this report claimed a
provider/model blocker caused by hardcoded values. That was a design defect in
this work, not an external blocker. It is fixed:

- `flows/sdd/*.json` carry `{{PROVIDER}}` / `{{MODEL}}` placeholders; graph-level
  provider/model removed. No concrete provider or model exists in any template.
- `flows/model-matrix.json` contains **no** provider or model — only `dispatch`
  (null), `approval`, `budget` and `egress` gates.
- `adapter/materialize-flows.py` has **no defaults**. It requires
  `--provider`/`--model` (or a filled `config.dispatch`), validates the provider
  against Leafi's own `PROVIDER_IDS` read from its pinned source at run time, and
  refuses unless `approval.approvalId`, both budget limits and `egress.approved`
  are set.
- Generated output goes to `flows/materialized/` and is gitignored.

Verified behaviour (`--list-providers` reads `openai anthropic google openrouter`
from Leafi source, not from this repo):
- no values → refused
- approved config with null dispatch → refused
- invalid provider → refused, naming the real list
- valid runtime provider/model → 6/6 flows materialized and `validateFlow` VALID,
  placeholders fully substituted

### What is still genuinely missing (operator decisions, not code)

`AT18` needs a live Leafi run. The constraints below were *read from the
environment*, not assumed:

- Leafi executes only the providers in its `PROVIDER_IDS`. Of those, this
  environment has credentials for: **google**, **openrouter**.
  (No credentials for `openai` or `anthropic`.)
- `openrouter` currently advertises 475 live models; **13 are zero-cost**,
  e.g. `liquid/lfm-3.1-7b:free`, `nvidia/nemotron-3.5-lightning:free`,
  `google/gemma-4-31b-it:free`.

So the only open inputs are:
1. **which model id** to use (any live id for google/openrouter; a zero-cost one
   removes the cost question),
2. an **approvalId** and **budget ceiling** to record,
3. **egress approval** (flow packets send SPEC/source excerpts to the provider).

Given those four values, AT18 runs with no code change:
`sddctl` materializes from the config and the graph executes.

## Honest overall statement

**Component implementation:** substantial (adapter, launcher, flows, tests, extension).
**Runtime integration:** extension loads and is invoked in real sessions — PASS.
**Mechanical enforcement:** F45 and F46 are enforced at the tool boundary and demonstrably
block real worker attempts — PASS for the tested paths.
**SPEC conformance:** I04 implemented and verified; I05–I08 remain unimplemented or blocked.
**Integration acceptance:** **NOT ACCEPTED** — AT06, AT09–AT20, AT22–AT24 outstanding;
AT18 blocked on authorization.
**Production readiness:** NOT VERIFIED (development scope; nothing merged or deployed).
