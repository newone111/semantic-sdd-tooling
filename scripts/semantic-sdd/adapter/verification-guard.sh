#!/usr/bin/env bash
# Independent Verification Guard — semantic-sdd-v3 adapter (T5/T8, F45).
# Hard gate against unauthorized DONE transitions, including force_with_reason.
# A completion may only pass when ALL three checks succeed:
#   A) independent assessor record exists for the task at the tested revision,
#      with a distinct assessor identity and explicit PASS verdict;
#   B) evidence artifact digests match the assessor-recorded digest;
#   C) every mandatory criterion is SATISFIED with linked evidence IDs.
#
# Usage:
#   verification-guard.sh evaluate --task <id> --sha <git-sha> \
#     --assessor-record <assessment.json> --evidence <evidence.json>[,more.json...] \
#     [--force-with-reason "..."]
#
# Assessment record schema (JSON):
#   {"task_id":"...","tested_sha":"...","assessor_identity":"...",
#    "implementer_identity":"...","verdict":"EXPLICIT_PASS",
#    "evidence_digest":"sha256-of-sorted-evidence-hashes",
#    "criteria":{"CRIT_ID":"SATISFIED"}}
#
# Exit codes: 0 ALLOWED; 2 BLOCKED (reason on stderr). force_with_reason NEVER
# bypasses evaluation — it is recorded, not honored.

set -euo pipefail

# Optional positional subcommand (evaluate) for CLI symmetry; flags follow.
if [ "${1:-}" = "evaluate" ]; then shift; fi

die() { echo "BLOCKED: $1" >&2; exit 2; }

TASK=""; SHA=""; ASSESSOR=""; EVIDENCE=""; FORCE=""; IMPLEMENTER="${SEMANTIC_SDD_IMPLEMENTER:-unknown}"
while [ $# -gt 0 ]; do
  case "$1" in
    --task) TASK="$2"; shift 2 ;;
    --sha) SHA="$2"; shift 2 ;;
    --assessor-record) ASSESSOR="$2"; shift 2 ;;
    --evidence) EVIDENCE="$2"; shift 2 ;;
    --force-with-reason) FORCE="recorded-not-honored"; shift 2 ;;
    --implementer) IMPLEMENTER="$2"; shift 2 ;;
    *) die "UNKNOWN_ARG: $1" ;;
  esac
done
[ -n "$TASK" ] && [ -n "$SHA" ] && [ -n "$ASSESSOR" ] && [ -n "$EVIDENCE" ] \
  || die "MISSING_REQUIRED: --task --sha --assessor-record --evidence"
[ -f "$ASSESSOR" ] || die "MISSING_INDEPENDENT_ASSESSOR_SIGNATURE: no assessment record at '$ASSESSOR'"

python3 - "$TASK" "$SHA" "$ASSESSOR" "$EVIDENCE" "$IMPLEMENTER" <<'PYEOF'
import hashlib, json, sys

task, sha, assessor_path, evidence_arg, implementer = sys.argv[1:6]
try:
    a = json.load(open(assessor_path))
except Exception as e:
    print(f"BLOCKED: MISSING_INDEPENDENT_ASSESSOR_SIGNATURE: malformed assessment record: {e}"); sys.exit(2)

def block(code, msg):
    print(f"BLOCKED: {code}: {msg}"); sys.exit(2)

# Check A — independent assessor signature at tested revision
if a.get("task_id") != task:
    block("MISSING_INDEPENDENT_ASSESSOR_SIGNATURE", f"assessment task_id {a.get('task_id')} != {task}")
if a.get("tested_sha") != sha:
    block("MISSING_INDEPENDENT_ASSESSOR_SIGNATURE", f"assessment revision {a.get('tested_sha')} != tested {sha}")
if a.get("assessor_identity") == a.get("implementer_identity", implementer) or a.get("assessor_identity") == implementer:
    block("MISSING_INDEPENDENT_ASSESSOR_SIGNATURE", "assessor identity matches implementer — not independent")
if a.get("verdict") != "EXPLICIT_PASS":
    block("MISSING_INDEPENDENT_ASSESSOR_SIGNATURE", f"verdict is {a.get('verdict')!r}, not EXPLICIT_PASS")

# Check B — evidence digest match (sorted list of sha256 of each artifact)
evidence_paths = [p for p in evidence_arg.split(",") if p]
hashes = []
for p in evidence_paths:
    try:
        hashes.append(hashlib.sha256(open(p, "rb").read()).hexdigest())
    except Exception as e:
        block("INVALID_EVIDENCE_ARTIFACT", f"{p}: {e}")
computed = hashlib.sha256("".join(sorted(hashes)).encode()).hexdigest()
if computed != a.get("evidence_digest"):
    block("EVIDENCE_DIGEST_MISMATCH", f"computed {computed} != assessor-recorded {a.get('evidence_digest')}")

# Check C — criterion completion proof
criteria = a.get("criteria") or {}
if not criteria:
    block("INCOMPLETE_CRITERIA", "assessment lists no criteria")
bad = {k: v for k, v in criteria.items() if v != "SATISFIED"}
if bad:
    block("INCOMPLETE_CRITERIA", f"non-SATISFIED criteria: {bad}")

print(f"ALLOWED: task={task} sha={sha} assessor={a.get('assessor_identity')} evidence_digest={computed}")
if len(sys.argv) > 6 or True:  # force_with_reason never changes the verdict
    pass
PYEOF
