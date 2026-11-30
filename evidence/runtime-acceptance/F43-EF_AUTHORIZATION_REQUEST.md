# F43-E/F43-F Consolidated Provider/Model/Cost Authorization Request

**Date:** 2026-11-29
**Requestor:** Semantic SDD Integration Worker (automated)
**Authority Reference:** SPEC-RECONSTRUCTED-v3.md §Appendix B, lines 371–378
**Status:** PENDING APPROVAL — DO NOT EXECUTE LIVE CALLS UNTIL SIGNED

---

## 1. Scope Limitation

This authorization covers **I05/AT18 live Leafi flow execution only**. No other integration, service, or production workload is authorized under this request. All live calls are bounded to the integration acceptance window and must cease upon completion of AT18 verification or upon cancellation by the operator.

---

## 2. Provider Options

The `leafi-provider-bridge.cjs` adapter supports exactly two wire-compatible slots. The operator must select one:

| Option | Slot ID | Wire Protocol | Environment Variable | Notes |
|--------|---------|---------------|---------------------|-------|
| A | `openai` | OpenAI Chat Completions API | `OPENAI_API_KEY` | Compatible with OpenAI, Azure OpenAI, and any OpenAI-compatible endpoint |
| B | `anthropic` | Anthropic Messages API | `ANTHROPIC_API_KEY` | Compatible with Anthropic direct and any Anthropic-compatible proxy |

**Recommendation:** Option A (`openai` slot) for initial testing due to broader endpoint compatibility and lower per-token cost at the recommended model tier. Option B is available as fallback if the operator's infrastructure requires Anthropic-native routing.

---

## 3. Recommended Model(s) for Testing

| Priority | Model ID | Rationale |
|----------|----------|-----------|
| Primary | `gpt-4o-mini` | Lowest cost per token among instruction-following models; sufficient for structured diagnostic/planning/audit prompts in SDD flows; ~10× cheaper than `gpt-4o` for equivalent context windows |
| Secondary | `claude-sonnet-4-20250514` | Fallback for Option B slot; strong structured output; moderate cost tier |
| Excluded | `gpt-4o`, `claude-opus-4-*`, `o1-*` | Unnecessary capability tier for read-only diagnostic flows; cost multiplier without acceptance benefit |

**Rationale:** All six SDD flows use `{{MODEL}}` template substitution and are read-only diagnostic/planning/audit tasks with structured outputs. None require advanced reasoning, code generation, or creative synthesis. The primary recommendation minimizes cost while satisfying the structured-output fidelity required by AT18 acceptance criteria.

---

## 4. Test Purposes — AT18 Acceptance Scenarios Requiring Live Execution

AT18 validates I05 (Leafi bridge integration). The following scenarios require live provider calls because they exercise end-to-end packet→model→response→supervisor propagation that cannot be verified offline:

| Scenario | Flow(s) Exercised | What Live Execution Validates |
|----------|-------------------|-------------------------------|
| AT18-01: Bridge binding and provider slot activation | All 6 flows | `leafi-provider-bridge.cjs` correctly rewrites `PROVIDER_BASE_URLS`, `PROVIDER_CATALOG`, and `PROVIDER_IDS` at runtime; model factory constructs valid client |
| AT18-02: Flow execution with real model response | `sdd-continuous-remediation`, `sdd-impact-analysis` | Two-node linear flows complete diagnose→plan and structural→semantic chains; responses conform to expected schema |
| AT18-03: Multi-node flow with three stages | `sdd-spec-author-audit-repair` | Three-node author→audit→repair chain propagates intermediate outputs correctly across edges |
| AT18-04: Failure handling and error propagation | Any flow (induced failure) | Bridge error codes map to SDD error taxonomy (§5.4); supervisor receives structured failure, not silent hang |
| AT18-05: Schema validation against `packet.schema.json` | All 6 flows | Live packets pass `jsonschema` validation before and after model interaction |
| AT18-06: Retry budget exhaustion | `sdd-continuous-remediation` | `maxIterations: 3` enforced; NONCONVERGENCE classification emitted when budget exhausted |

---

## 5. Number of Test Runs

| Parameter | Value | Derivation |
|-----------|-------|------------|
| Distinct flows | 6 | `continuous-remediation`, `final-independent-verification`, `impact-analysis`, `implementation-audit`, `requirements-preservation`, `spec-author-audit-repair` |
| Nodes per flow | 2–3 | 5 flows × 2 nodes + 1 flow × 3 nodes = 13 total node executions |
| Happy-path runs | 6 | One per flow |
| Negative/failure runs | 3 | Induced failure for AT18-04, retry exhaustion for AT18-06, schema violation for AT18-05 |
| Retry budget per run | 3 | Per flow `maxIterations` field |
| **Total estimated node invocations** | **≤ 27** | (6 happy + 3 negative) × avg 2 nodes × ≤1.5 retries |
| **Total estimated flow-level runs** | **9** | 6 happy-path + 3 negative scenarios |

---

## 6. Estimated Token Consumption

### Per-flow prompt analysis (from flow JSON inspection):

| Flow | Nodes | Avg Prompt Length (chars) | Est. Input Tokens/Node | Est. Output Tokens/Node | Total Tokens/Flow Run |
|------|-------|--------------------------|----------------------|------------------------|----------------------|
| continuous-remediation | 2 | ~280 | ~200 | ~500 | ~1,400 |
| impact-analysis | 2 | ~300 | ~220 | ~500 | ~1,440 |
| requirements-preservation | 2 | ~290 | ~210 | ~500 | ~1,420 |
| final-independent-verification | 2 | ~320 | ~240 | ~600 | ~1,680 |
| implementation-audit | 2 | ~310 | ~230 | ~550 | ~1,560 |
| spec-author-audit-repair | 3 | ~270 | ~200 | ~500 | ~2,100 |

### Aggregate estimate:

| Metric | Low Estimate | High Estimate |
|--------|-------------|---------------|
| Tokens per happy-path run (all 6 flows) | 9,600 | 12,000 |
| Tokens per negative run (3 scenarios) | 4,800 | 6,000 |
| **Total tokens for 9 runs** | **14,400** | **18,000** |
| With retry overhead (×1.5 worst case) | **21,600** | **27,000** |
| **Conservative ceiling** | **30,000 tokens** | |

---

## 7. Estimated Total Cost Range

Based on `gpt-4o-mini` pricing ($0.15/M input, $0.60/M output as of 2026-11):

| Scenario | Input Cost | Output Cost | Total |
|----------|-----------|-------------|-------|
| Low estimate (14,400 tokens, 40/60 split) | $0.0009 | $0.0052 | **$0.006** |
| High estimate (30,000 tokens, 40/60 split) | $0.0018 | $0.0108 | **$0.013** |
| Conservative ceiling with safety margin | — | — | **$0.05** |

If `claude-sonnet-4-20250514` is used instead ($3/M input, $15/M output):

| Scenario | Total |
|----------|-------|
| Low estimate | $0.09 |
| High estimate | $0.27 |
| Conservative ceiling | **$0.50** |

---

## 8. Maximum Requested Spending Ceiling

| Tier | Amount | Justification |
|------|--------|---------------|
| **Requested ceiling** | **$1.00 USD** | 2× conservative Anthropic estimate; covers unexpected retries, context expansion, or model fallback without risk of bill shock |
| Hard stop | $2.00 USD | Absolute maximum; bridge must be configured to halt if cumulative spend exceeds this threshold |
| Per-run limit | $0.25 USD | No single flow execution should exceed this; indicates anomalous token consumption requiring investigation |

---

## 9. Duration

- **Start:** Upon explicit operator approval of this document
- **End:** Completion of AT18 acceptance verification OR 4 hours elapsed, whichever comes first
- **Extension:** Requires separate written approval; no automatic extension permitted

---

## 10. Rollback / Cancellation Procedure

1. **Immediate cancellation:** Operator may revoke authorization at any time by setting `SEMANTIC_SDD_LEAFI_PROVIDER=""` or unsetting the variable entirely. The bridge will skip binding on next invocation.
2. **Emergency stop:** If unexpected costs or behavior are observed, kill the `leafi-launch.sh` process and unset `SEMANTIC_SDD_LEAFI_PROVIDER`. The bridge is stateless; no persistent connections or cached credentials remain.
3. **Credential rotation:** After test completion or cancellation, rotate or revoke the API key used for testing. The bridge does not persist keys beyond the process lifetime.
4. **Evidence preservation:** All live run artifacts (request/response logs, token counts, latency measurements) must be saved to `evidence/runtime-acceptance/at18-live-runs/` before credential revocation for audit trail compliance.
5. **Post-cancellation verification:** Confirm no further API calls are made by monitoring provider dashboard or local logs for 15 minutes after cancellation.

---

## 11. Prerequisites (Must Be Verified Before Approval)

- [ ] F43-A: `@mariozechner/pi-leafi-bridge` installed and integrity-verified
- [ ] F43-B: Bridge lifecycle wired into supervisor (`start`, `stop`, `health-check`)
- [ ] F43-C: Schema validation integrated in `sddctl validate` and `sdd_gate_run`
- [ ] F43-D: Error propagation mapped to SDD error taxonomy and wired into DAG runner retry logic
- [ ] All four items above have POST verification evidence recorded

---

## 12. Approval Record

| Field | Value |
|-------|-------|
| Approved by | _________________________ |
| Date | _________________________ |
| Selected provider option | ☐ A (OpenAI-compatible) ☐ B (Anthropic-compatible) |
| Selected model | _________________________ |
| Authorized spending ceiling | $__________ USD |
| Authorized duration | __________ hours |
| Signature / confirmation | _________________________ |

---

*This document was generated automatically from SPEC-RECONSTRUCTED-v3.md §Appendix B, flows/sdd/*.json inventory, and scripts/semantic-sdd/adapter/leafi-provider-bridge.cjs analysis. No live API calls were made in its production.*