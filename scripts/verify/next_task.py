#!/usr/bin/env python3
"""Minimal Pi integration for the SPEC 2.6 execution controller.

This is the WHOLE of the Pi integration. It deliberately does NOT implement:

  * context-utilization monitoring  (Pi 1.1.0 auto-compacts natively)
  * context-triggered subprocess restarts (native Pi compaction handles it)
  * a session manager or Pi session reconstruction (Pi owns its sessions)

It only provides the one thing Pi cannot do on its own: a durable,
dependency-aware decision about WHICH TODO to work next, and a way to record
the outcome. Pi's own session, compaction and continuity behaviour are left
completely intact.

Contract source: contracts/epic-2.6/v26.2/exec_controller.yaml
All scheduling, retry, ledger and evidence logic lives in exec_controller.py and
is reused unmodified. This file adds no new state machine.

Usage (all output machine-readable on stdout, diagnostics on stderr):

  next_task.py next     [--registry R] [--ledger L] [--gate READY|NOT_READY]
  next_task.py record   --task ID --ok|--failed "message" [--evidence FP]
  next_task.py status   [--registry R] [--ledger L]

Exit codes:
  0  a task is available (or the command succeeded)
  3  no executable task remains (STOP) -- callers continue on other work
  4  blocked by an authorization/owner boundary (human input required)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/lib")

from exec_controller import (  # noqa: E402
    Controller, D_CONTINUE, D_STOP, Ledger, LedgerError,
    T_IMPLEMENTED, T_BLOCKED, T_PENDING, flow_decision,
)

DEFAULT_REGISTRY = os.path.join("contracts", "epic-2.6", "v26.2", "registry.yaml")
DEFAULT_LEDGER = os.path.join(".evidence", "epic-2.6", "v26.2", "exec-ledger.json")

EXIT_OK = 0
EXIT_NO_WORK = 3
EXIT_BLOCKED = 4


def load_registry(path: str) -> dict:
    """Load the registry. Fails loudly rather than mis-parsing it."""
    try:
        import yaml  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "PyYAML is required to read the v26.2 registry; refusing to "
            f"guess at its structure ({exc})."
        )
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _todos_from_registry(reg: dict) -> dict:
    """Normalise whatever shape the registry uses into the controller's schema."""
    todos = []
    for entry in reg.get("todos", []) or []:
        if isinstance(entry, str):
            todos.append({"id": entry, "depends_on": []})
            continue
        tid = entry.get("id") or entry.get("task_id") or entry.get("name")
        if not tid:
            continue
        deps = entry.get("depends_on") or entry.get("dependencies") or []
        if isinstance(deps, str):
            deps = [deps]
        todos.append({
            "id": tid,
            "depends_on": [d for d in deps if d],
            "evidence_dir": entry.get("evidence_dir"),
        })
    return {"todos": todos,
            "open_owner_decisions": reg.get("open_owner_decisions", {})}


def _emit(payload: dict) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def cmd_next(args) -> int:
    reg = _todos_from_registry(load_registry(args.registry))
    ctrl = Controller(reg, args.ledger)
    decision = flow_decision(ctrl, args.gate)

    if decision.action == D_CONTINUE:
        _emit({
            "action": D_CONTINUE,
            "task": decision.task,
            "depends_on": ctrl.deps(decision.task) if decision.task else [],
            "gate_verdict": decision.gate_verdict,
            "note": "Context management is Pi-native (auto-compaction). "
                    "This dispatcher only selects the next task.",
        })
        return EXIT_OK

    # No executable task: report precisely why, and let the caller decide.
    pending = [t for t in sorted(ctrl.tasks) if ctrl.state(t) == T_PENDING]
    blocked = [t for t in pending if ctrl.block_reasons(t)]
    requires_human = any(
        "owner decision" in " ".join(ctrl.block_reasons(t)) for t in blocked)
    _emit({
        "action": D_STOP,
        "reason": decision.reason,
        "gate_verdict": decision.gate_verdict,
        "completed": decision.completed,
        "blocked": {t: ctrl.block_reasons(t) for t in blocked},
        "requires_human": requires_human,
    })
    return EXIT_BLOCKED if requires_human else EXIT_NO_WORK


def cmd_record(args) -> int:
    ctrl = Controller(_todos_from_registry(load_registry(args.registry)), args.ledger)
    tid = args.task
    if args.ok:
        ctrl.record_ok(tid, args.evidence)
        _emit({"task": tid, "state": T_IMPLEMENTED, "evidence": args.evidence})
        return EXIT_OK
    d = ctrl.record_failure(tid, args.message, tool=args.tool, operation=tid)
    _emit({"task": tid, "state": ctrl.state(tid), "action": d.action,
           "reason": d.reason, "attempts": ctrl.ledger.task(tid).get("attempts")})
    return EXIT_OK


def cmd_status(args) -> int:
    ctrl = Controller(_todos_from_registry(load_registry(args.registry)), args.ledger)
    rows = {}
    for t in sorted(ctrl.tasks):
        rows[t] = {"state": ctrl.state(t),
                   "complete": ctrl.is_complete(t),
                   "blockers": ctrl.block_reasons(t)}
    _emit({"tasks": rows,
           "ready": ctrl.ready_tasks(),
           "complete": sorted(t for t in rows if rows[t]["complete"])})
    return EXIT_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="next_task.py")
    ap.add_argument("--registry", default=DEFAULT_REGISTRY)
    ap.add_argument("--ledger", default=DEFAULT_LEDGER)
    ap.add_argument("--gate", default=None,
                    help="release gate verdict; NEVER affects scheduling (CX-SEPARATION)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("next")
    r = sub.add_parser("record")
    r.add_argument("--task", required=True)
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--ok", action="store_true")
    g.add_argument("--failed", action="store_true")
    r.add_argument("message", nargs="?", default="unspecified failure")
    r.add_argument("--evidence", default=None)
    r.add_argument("--tool", default="task")
    sub.add_parser("status")
    args = ap.parse_args(argv)

    try:
        return {"next": cmd_next, "record": cmd_record, "status": cmd_status}[args.cmd](args)
    except LedgerError as exc:
        _emit({"error": "ledger", "detail": str(exc)})
        return 2


if __name__ == "__main__":
    sys.exit(main())