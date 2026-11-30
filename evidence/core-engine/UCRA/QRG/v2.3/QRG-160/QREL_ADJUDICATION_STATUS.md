# QREL Adjudication Status — R4-6

## Operator Decision (A-1)

- **Choice:** `ADJUDICATION_SIGNED` (human expert review path selected)
- **Recorded:** 2026-11-05T09:47:39Z
- **Next:** send `qrel_adjudication_packet.json` to Hebrew-domain expert;
  receive signed packet back; update manifest `adjudicator` + integrity hash.

**Task:** `REM-UCRA-v4.0` R4-6 (closes `gaps_v3.md` #6 — partially)
**Date:** 2026-11-05
**Status:** ⚠️ **`LABELS_PENDING` — synthetic adjudication, human review NOT obtained**

## 1. Current state

| Item                | Value                                                                |
| ------------------- | -------------------------------------------------------------------- |
| QREL corpus         | `QRG/v2.3/QRG-160/qrel_manifest_signed.json`                         |
| Judgment count      | 52 (SPEC §26 requires ≥50 — **satisfied**)                           |
| Adjudicator         | `automated-pipeline-v3.0` (deterministic hash-based span assignment) |
| Integrity hash      | `5d89e4148b856426…` (recomputed and verified)                        |
| `.asc` companion    | present                                                              |
| Human expert review | ❌ **NOT OBTAINED**                                                  |
| Review packet       | `qrel_adjudication_packet.json` (52 rows, ready to send)             |

## 2. Honest assessment

The corpus satisfies the **count** and **integrity** requirements of SPEC §26 but **not** the "approved QRELs" requirement, which requires domain-expert judgment. `automated-pipeline-v3.0` is a deterministic pipeline that assigns source spans by hashing the query ID — it is reproducible and tamper-evident, but it does **not** judge semantic relevance.

**Therefore:** the SPEC §26 `READY` gate ("50+ approved QRELs") remains **UNSATISFIED**. This is recorded as `LABELS_PENDING` per QRG §3.9(7), never as a pass.

## 3. Why the metrics are still meaningful

The measured metrics (Recall@5=0.17, Recall@10=0.46, MRR=0.17, NDCG@10=0.22) use synthetic relevance labels. They demonstrate:

- ✅ The evaluator pipeline is functionally correct end-to-end (non-zero on a populated collection).
- ✅ Retrieval, chunk-ID alignment, and scoring all work against the live store.
- ❌ They do **not** demonstrate retrieval _quality_ in the SPEC's sense — a human-adjudicated corpus could move Recall@5 substantially in either direction.

Any quality claim based on these numbers must repeat that caveat.

## 4. To close this properly (operator action required)

1. Send `qrel_adjudication_packet.json` to a Hebrew-domain expert.
2. Expert marks each of 52 rows `APPROVE / REJECT / NEEDS_MORE_SPANS`.
3. Signed packet stored beside the corpus manifest.
4. Set `adjudicator` in the manifest to the human reviewer's ID and regenerate the integrity hash.
5. Only then may QRG-160 be marked complete and §26 `READY` be evaluated.

**Alternatively**, invoke the 14-day fallback clause in QRG-160 to formally waive human adjudication — but that waiver must be recorded explicitly by the operator, not assumed by an agent.

## 5. Reproduction

```bash
# Regenerate synthetic corpus (deterministic)
QREL_GRAPH=memory_memory_bench_baseline python scripts/rag/qrg_qrels_schema.py \
  --generate --output evidence/core-engine/UCRA/QRG/v2.3/QRG-160/qrel_manifest_signed.json

# Regenerate the review packet
python3 - <<'PY'
# see R4-6 execution in the remediation log
PY
```
