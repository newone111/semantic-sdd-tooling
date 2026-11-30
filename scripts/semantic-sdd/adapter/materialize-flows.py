#!/usr/bin/env python3
"""Materialize the six SDD Leafi flows from an explicitly supplied dispatch config.

Design rule: this tool contains NO provider, NO model, and NO default. Values are
supplied by the operator at run time (``--provider``/``--model``, or the
``dispatch`` block of the config file once filled in). Provider validity is
checked against the Leafi checkout's own ``PROVIDER_IDS``, read from the pinned
source at run time — never hardcoded here.

Fail-closed: with no dispatch values, or an unapproved config, nothing is written.

Usage:
  materialize-flows.py --provider P --model M [--config PATH] [--out DIR]
  materialize-flows.py --config PATH        # uses config.dispatch if set
  materialize-flows.py --check [--config PATH]
  materialize-flows.py --list-providers     # prints Leafi's PROVIDER_IDS

Templates live in flows/sdd/*.json and carry ``{{PROVIDER}}`` / ``{{MODEL}}``
placeholders. Only materialized output under --out is executable.

Exit: 0 ok; 1 refusal/validation failure; 2 bad input.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

HERE = Path(__file__).resolve()
REPO = HERE.parent.parent.parent.parent  # scripts/semantic-sdd/adapter -> repo root
FLOW_DIR = REPO / "flows" / "sdd"
DEFAULT_CONFIG = REPO / "flows" / "model-matrix.json"
# Written by `sddctl providers set`; supplies slot/model from the live binding.
DEFAULT_PROVIDER_FILE = Path(
    os.environ.get("SEMANTIC_SDD_STATE_DIR") or (Path(tempfile.gettempdir()) / "semantic-sdd")
) / "leafi-provider.json"
DEFAULT_OUT = REPO / "flows" / "materialized"
# Leafi checkout, used only for (a) PROVIDER_IDS and (b) real validateFlow.
DEFAULT_LEAFI_ROOT = Path(
    os.environ.get("LEAFI_VALIDATION_ROOT") or (Path(tempfile.gettempdir()) / "leafi-discovery")
)

PLACEHOLDER_PROVIDER = "{{PROVIDER}}"
PLACEHOLDER_MODEL = "{{MODEL}}"

READ_PROVIDERS_JS = """
const t = require(process.argv[2] + '/dist/domain/types.js');
process.stdout.write(JSON.stringify(t.PROVIDER_IDS || []));
"""

VALIDATE_JS = """
const { validateFlow } = require(process.argv[2] + '/dist/app/flow-validation.js');
const fs = require('fs');
const graph = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const r = validateFlow(graph, { maxParallelNodes: 1 });
process.stdout.write(JSON.stringify({ issues: r.issues || [], warnings: r.warnings || [] }));
"""


def die(msg: str, code: int = 1) -> NoReturn:
    print(f"MATERIALIZE_REFUSED: {msg}", file=sys.stderr)
    raise SystemExit(code)


def leafi_provider_ids(leafi_root: Path) -> list[str]:
    """Read PROVIDER_IDS from the pinned Leafi source. No local hardcoding."""
    entry = leafi_root / "dist" / "domain" / "types.js"
    if not entry.is_file():
        die(f"cannot read Leafi PROVIDER_IDS: {entry} not found", 2)
    proc = subprocess.run(
        ["node", "-e", READ_PROVIDERS_JS, "leafi", str(leafi_root)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        die(f"failed to read PROVIDER_IDS: {(proc.stderr or proc.stdout)[-300:]}", 2)
    try:
        ids = json.loads(proc.stdout)
    except json.JSONDecodeError:
        die(f"PROVIDER_IDS output not JSON: {proc.stdout[:200]!r}", 2)
    if not isinstance(ids, list) or not ids:
        die("PROVIDER_IDS empty or malformed", 2)
    return ids


def validate_graph(leafi_root: Path, graph_path: Path) -> tuple[bool, list, list]:
    entry = leafi_root / "dist" / "app" / "flow-validation.js"
    if not entry.is_file():
        return False, [{"code": "VALIDATOR_UNAVAILABLE", "message": str(entry)}], []
    proc = subprocess.run(
        ["node", "-e", VALIDATE_JS, "leafi", str(leafi_root), str(graph_path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return False, [{"code": "VALIDATOR_ERROR", "message": (proc.stderr or proc.stdout)[-400:]}], []
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return False, [{"code": "VALIDATOR_OUTPUT", "message": f"{exc}: {proc.stdout[-200:]}"}], []
    return (not payload["issues"]), payload["issues"], payload["warnings"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Materialize SDD flows (no defaults, no assumptions)")
    parser.add_argument("--provider")
    parser.add_argument("--model")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--leafi-root", default=str(DEFAULT_LEAFI_ROOT))
    parser.add_argument("--provider-file", default=str(DEFAULT_PROVIDER_FILE))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--list-providers", action="store_true")
    args = parser.parse_args()

    leafi_root = Path(args.leafi_root)

    if args.list_providers:
        print(" ".join(leafi_provider_ids(leafi_root)))
        return 0

    config_path = Path(args.config)
    if not config_path.is_file():
        die(f"config not found: {config_path}", 2)
    try:
        config = json.loads(config_path.read_text())
    except json.JSONDecodeError as exc:
        die(f"config is not valid JSON: {exc}", 2)

    templates = sorted(FLOW_DIR.glob("*.json"))
    if not templates:
        die(f"no flow templates under {FLOW_DIR}", 2)

    # Resolve dispatch values: explicit flags win, then the live provider binding
    # written by `sddctl providers set`, then the config's dispatch block. No defaults.
    binding: dict = {}
    provider_file = Path(args.provider_file)
    if provider_file.is_file():
        try:
            binding = json.loads(provider_file.read_text())
        except json.JSONDecodeError as exc:
            die(f"provider binding is not valid JSON ({provider_file}): {exc}", 2)

    dispatch = config.get("dispatch") or {}
    provider = args.provider or binding.get("slot") or dispatch.get("provider")
    model = args.model or binding.get("model") or dispatch.get("model")
    vendor = binding.get("providerId") or provider

    valid_providers = leafi_provider_ids(leafi_root)

    if args.check:
        print(f"CONFIG: {config_path}")
        print(f"  templates: {len(templates)} (placeholders {PLACEHOLDER_PROVIDER}/{PLACEHOLDER_MODEL})")
        print(f"  Leafi PROVIDER_IDS (read from source): {' '.join(valid_providers)}")
        print(f"  resolved provider: {provider or '(not supplied)'}")
        print(f"  resolved model:    {model or '(not supplied)'}")
        missing = []
        if not provider:
            missing.append("provider")
        if not model:
            missing.append("model")
        if config.get("approved") is not True and (config.get("approval") or {}).get("approvalId") is None:
            missing.append("approval.approvalId")
        budget = config.get("budget") or {}
        if budget.get("maxUsdPerFlowRun") is None or budget.get("maxUsdPerTotalRun") is None:
            missing.append("budget limits")
        if (config.get("egress") or {}).get("approved") is not True:
            missing.append("egress.approved")
        if missing:
            print(f"CHECK: materialization BLOCKED pending: {', '.join(missing)}")
        else:
            print("CHECK: dispatch fully specified and approved")
        return 0

    # ── Fail-closed gates ───────────────────────────────────────────────────
    if not provider or not model:
        die(
            "no dispatch provider/model supplied. Pass --provider/--model or fill config.dispatch. "
            f"Leafi accepts only: {' '.join(valid_providers)} (read from its source). "
            "This tool has no defaults by design."
        )
    if provider not in valid_providers:
        die(
            f"provider {provider!r} is not accepted by Leafi. "
            f"Its PROVIDER_IDS are: {' '.join(valid_providers)}"
        )

    approval_id = (config.get("approval") or {}).get("approvalId")
    if approval_id is None:
        die("config has no approval.approvalId; dispatch is not authorized")
    budget = config.get("budget") or {}
    if budget.get("maxUsdPerFlowRun") is None or budget.get("maxUsdPerTotalRun") is None:
        die("config has no budget limits (maxUsdPerFlowRun/maxUsdPerTotalRun)")
    if (config.get("egress") or {}).get("approved") is not True:
        die("egress is not approved; flow packets would send source text to a provider")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    index: dict[str, dict] = {}
    failures = 0
    for template in templates:
        raw = template.read_text()
        if PLACEHOLDER_PROVIDER not in raw or PLACEHOLDER_MODEL not in raw:
            die(f"{template.name}: missing {PLACEHOLDER_PROVIDER}/{PLACEHOLDER_MODEL} placeholders", 2)
        try:
            graph = json.loads(raw)
        except json.JSONDecodeError as exc:
            die(f"{template.name}: invalid JSON: {exc}", 2)

        for node in graph.get("nodes", []):
            node["provider"] = provider
            node["model"] = model
        graph["dispatch"] = {
            "provider": provider,
            "model": model,
            "approvalId": approval_id,
            "vendor": vendor,
            "source": f"provider binding {provider_file}" if binding else "explicit arguments",
            "materializedFrom": template.name,
        }

        target = out_dir / template.name
        target.write_text(json.dumps(graph, indent=2, sort_keys=True) + "\n")

        ok, issues, warnings = validate_graph(leafi_root, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        index[template.name] = {
            "digest": digest,
            "provider": provider,
            "model": model,
            "nodes": len(graph.get("nodes", [])),
            "valid": ok,
            "issues": issues,
            "warnings": len(warnings),
        }
        print(f"  {'VALID' if ok else 'INVALID'}  {template.name}  sha256={digest[:16]}... warnings={len(warnings)}")
        if not ok:
            failures += 1
            for issue in issues:
                print(f"      issue: {issue.get('code')}: {issue.get('message')}", file=sys.stderr)

    index_path = out_dir / "INDEX.json"
    index_path.write_text(
        json.dumps(
            {
                "config": str(config_path),
                "approvalId": approval_id,
                "provider": provider,
                "model": model,
                "flows": index,
                "allValid": failures == 0,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    print(f"MATERIALIZED: {len(index)} flows -> {out_dir}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
