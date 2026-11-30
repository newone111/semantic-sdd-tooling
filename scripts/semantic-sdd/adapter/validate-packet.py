#!/usr/bin/env python3
"""Validate a Leafi flow packet JSON against packet.schema.json (F43-C).

Provider-independent offline/static validation. Uses only Python stdlib
(json + structural checks) so no npm/jsonschema dependency is required.

Usage:
  validate-packet.py <packet.json>
  validate-packet.py --stdin
  echo '{"id":"x",...}' | validate-packet.py --stdin

Exit: 0 PASS; 1 FAIL (validation errors printed to stderr); 2 bad input.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, NoReturn

HERE = Path(__file__).resolve()
SCHEMA_PATH = HERE.parent.parent / "packet.schema.json"


def die(msg: str, code: int = 1) -> NoReturn:
    print(f"VALIDATE_PACKET_FAIL: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_schema() -> dict:
    if not SCHEMA_PATH.is_file():
        die(f"schema not found: {SCHEMA_PATH}", 2)
    try:
        return json.loads(SCHEMA_PATH.read_text())
    except json.JSONDecodeError as exc:
        die(f"schema is not valid JSON: {exc}", 2)


def check_type(value: Any, expected: str, path: str) -> list[str]:
    """Check JSON type matches schema type string."""
    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    py_type = type_map.get(expected)
    if py_type is None:
        return []
    # In JSON, booleans are not integers despite Python bool being subclass of int
    if expected == "integer" and isinstance(value, bool):
        return [f"{path}: expected integer, got boolean"]
    if expected == "number" and isinstance(value, bool):
        return [f"{path}: expected number, got boolean"]
    if not isinstance(value, py_type):
        actual = type(value).__name__
        return [f"{path}: expected {expected}, got {actual}"]
    return []


def validate_node(node: Any, idx: int) -> list[str]:
    """Validate a single node object against schema node definition."""
    errors: list[str] = []
    prefix = f"nodes[{idx}]"

    if not isinstance(node, dict):
        return [f"{prefix}: expected object, got {type(node).__name__}"]

    required = ["id", "model", "provider", "prompt"]
    for field in required:
        if field not in node:
            errors.append(f"{prefix}: missing required field '{field}'")

    for field, value in node.items():
        if field in ("id", "label", "model", "provider", "prompt"):
            errors.extend(check_type(value, "string", f"{prefix}.{field}"))
            if field != "label" and isinstance(value, str) and len(value) == 0:
                errors.append(f"{prefix}.{field}: must not be empty")
        elif field == "inputs":
            errors.extend(check_type(value, "array", f"{prefix}.{field}"))
            if isinstance(value, list):
                for i, item in enumerate(value):
                    errors.extend(check_type(item, "string", f"{prefix}.{field}[{i}]"))
        elif field == "audience":
            errors.extend(check_type(value, "boolean", f"{prefix}.{field}"))
        elif field == "maxIterations":
            errors.extend(check_type(value, "integer", f"{prefix}.{field}"))
            if isinstance(value, int) and not isinstance(value, bool) and value < 1:
                errors.append(f"{prefix}.{field}: must be >= 1")
        elif field == "permissions":
            errors.extend(check_type(value, "object", f"{prefix}.{field}"))
            if isinstance(value, dict):
                allowed = {"web", "bash", "file", "mcp", "email"}
                for k, v in value.items():
                    if k not in allowed:
                        errors.append(f"{prefix}.{field}: unknown key '{k}'")
                    else:
                        errors.extend(check_type(v, "boolean", f"{prefix}.{field}.{k}"))

    return errors


def validate_edge(edge: Any, idx: int) -> list[str]:
    """Validate a single edge object."""
    errors: list[str] = []
    prefix = f"edges[{idx}]"

    if not isinstance(edge, dict):
        return [f"{prefix}: expected object, got {type(edge).__name__}"]

    for field in ("id", "source", "target"):
        if field not in edge:
            errors.append(f"{prefix}: missing required field '{field}'")
        else:
            errors.extend(check_type(edge[field], "string", f"{prefix}.{field}"))
            if isinstance(edge[field], str) and len(edge[field]) == 0:
                errors.append(f"{prefix}.{field}: must not be empty")

    return errors


def validate_packet(packet: Any) -> list[str]:
    """Validate a parsed packet against the schema structure."""
    errors: list[str] = []

    if not isinstance(packet, dict):
        return ["root: expected object, got " + type(packet).__name__]

    # Required top-level fields
    for field in ("id", "name", "nodes"):
        if field not in packet:
            errors.append(f"root: missing required field '{field}'")

    # id
    if "id" in packet:
        errors.extend(check_type(packet["id"], "string", "id"))
        if isinstance(packet["id"], str) and len(packet["id"]) == 0:
            errors.append("id: must not be empty")

    # name
    if "name" in packet:
        errors.extend(check_type(packet["name"], "string", "name"))
        if isinstance(packet["name"], str) and len(packet["name"]) == 0:
            errors.append("name: must not be empty")

    # description (optional)
    if "description" in packet:
        errors.extend(check_type(packet["description"], "string", "description"))

    # permissions (optional)
    if "permissions" in packet:
        perms = packet["permissions"]
        errors.extend(check_type(perms, "object", "permissions"))
        if isinstance(perms, dict):
            allowed = {"file", "bash", "mcp", "web", "email"}
            for k, v in perms.items():
                if k not in allowed:
                    errors.append(f"permissions: unknown key '{k}'")
                else:
                    errors.extend(check_type(v, "boolean", f"permissions.{k}"))

    # dispatch (optional)
    if "dispatch" in packet:
        disp = packet["dispatch"]
        errors.extend(check_type(disp, "object", "dispatch"))
        if isinstance(disp, dict):
            for field in ("provider", "model", "approvalId"):
                if field in disp:
                    errors.extend(check_type(disp[field], "string", f"dispatch.{field}"))
                    if isinstance(disp[field], str) and len(disp[field]) == 0:
                        errors.append(f"dispatch.{field}: must not be empty")

    # nodes (required)
    if "nodes" in packet:
        nodes = packet["nodes"]
        errors.extend(check_type(nodes, "array", "nodes"))
        if isinstance(nodes, list):
            if len(nodes) == 0:
                errors.append("nodes: must have at least 1 item")
            for i, node in enumerate(nodes):
                errors.extend(validate_node(node, i))

    # edges (optional)
    if "edges" in packet:
        edges = packet["edges"]
        errors.extend(check_type(edges, "array", "edges"))
        if isinstance(edges, list):
            for i, edge in enumerate(edges):
                errors.extend(validate_edge(edge, i))

    return errors


def main() -> int:
    if len(sys.argv) < 2:
        die("Usage: validate-packet.py <packet.json> | --stdin", 2)

    source = sys.argv[1]

    if source == "--stdin":
        raw = sys.stdin.read()
        label = "<stdin>"
    else:
        p = Path(source)
        if not p.is_file():
            die(f"packet file not found: {source}", 2)
        raw = p.read_text()
        label = source

    try:
        packet = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"FAIL: {label} is not valid JSON: {exc}", file=sys.stderr)
        return 1

    errors = validate_packet(packet)

    if errors:
        print(f"FAIL: {label} ({len(errors)} error(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"PASS: {label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
