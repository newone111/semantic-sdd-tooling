#!/usr/bin/env bash
# FG-C2a: no unhandled interactive elements in RAG UI (multiline-aware).
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
BAD=0
DETAILS=""
for f in $(grep -rl "DropdownMenuItem" client/src/components/RAG --include="*.tsx" | grep -v test); do
  # split on each DropdownMenuItem and check the following 6 lines for onClick
  while IFS= read -r block; do
    if ! echo "$block" | grep -q "onClick"; then
      BAD=$((BAD+1))
      DETAILS="$DETAILS\n  $f: unhandled DropdownMenuItem: $(echo "$block" | tr '\n' ' ' | sed 's/  */ /g' | cut -c1-90)"
    fi
  done < <(awk '/<DropdownMenuItem/{buf=$0; n=1; next} n&&n<=6{buf=buf"\n"$0; n++; next} /<\/DropdownMenuItem>/{print buf; buf=""; n=0}' "$f")
done
if [ "$BAD" -eq 0 ]; then
  echo "FG-C2a PASS: no unhandled DropdownMenuItems in RAG UI"
  exit 0
else
  echo -e "FG-C2a FAIL: $BAD unhandled DropdownMenuItems:$DETAILS"
  exit 1
fi
