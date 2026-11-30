#!/usr/bin/env python3
"""FG-C2a: no unhandled interactive elements in RAG UI (multiline-aware)."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
bad = []
for f in sorted((root / "client/src/components/RAG").rglob("*.tsx")):
    if "test" in str(f) or "__tests__" in str(f):
        continue
    src = f.read_text(encoding="utf-8")
    for m in re.finditer(r"<DropdownMenuItem\b[^>]*>", src):
        # collect until matching close (self-closing or block)
        if m.group(0).rstrip().endswith("/>"):
            block = m.group(0)
        else:
            end = src.find("</DropdownMenuItem>", m.end())
            block = src[m.start():end] if end != -1 else m.group(0)
        if "onClick" not in block:
            label = re.search(r"localize\('([^']+)'|>([^<{]+)<", block)
            bad.append(f"{f.relative_to(root)}: unhandled DropdownMenuItem ({label.group(1) if label and label.group(1) else label.group(2) if label else '?'})")

if bad:
    print(f"FG-C2a FAIL: {len(bad)} unhandled DropdownMenuItems")
    for b in bad:
        print("  " + b)
    sys.exit(1)
print("FG-C2a PASS: no unhandled DropdownMenuItems in RAG UI")
