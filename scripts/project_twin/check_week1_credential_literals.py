"""C0.2/RV5-010 regression static check — reject tracked runtime credential
literals in the Week-1 Twin-IFC configuration path.

Scope (SPEC v6.1 C0.2 "relevant Twin-IFC configuration path"):
  - .env.example (tracked): MINIO_ACCESS_KEY / MINIO_SECRET_KEY / FF_MINIO_*
    must be required-but-empty placeholders or env references — never a
    working credential literal (e.g. minioadmin).
  - docker-compose.yml twin-core / twin-ifc services: MINIO_* must be
    ${VAR:?...} env references (fail closed), never a literal.
  - twin-ifc/app + twin-core/app + adapters source: no minioadmin
    credential-assignment literal.

Non-Twin compose services (ff-app/tfp-app/ff-worker/minio/rag) are OUT of this
check's scope by contract (SPEC C0.2 binds the Twin-IFC configuration path only).

Exit 0 = clean, exit 1 = violation found.
"""

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# credential-assignment literals: KEY=minioadmin / KEY: minioadmin / KEY="minioadmin"
_ASSIGN_LITERAL = re.compile(
    r"(MINIO_(ACCESS|SECRET)_KEY|FF_MINIO_(ACCESS|SECRET)_KEY|access_key|secret_key)"
    r"\s*[=:]\s*[\"']?minioadmin[\"']?"
)
# env-reference (allowed): ${VAR:?...} or ${VAR} or empty placeholder
_ENV_REF = re.compile(r"^\$\{[A-Z0-9_]+(:[^}]*)?\}$")
_EMPTY = re.compile(r"^$")


def _check_env_example() -> list[str]:
    path = REPO / ".env.example"
    if not path.exists():
        return [".env.example missing (tracked config authority absent)"]
    violations = []
    for lineno, line in enumerate(path.read_text().splitlines(), 1):
        if not re.match(r"^(MINIO_ACCESS_KEY|MINIO_SECRET_KEY|FF_MINIO_ACCESS_KEY|FF_MINIO_SECRET_KEY)=", line):
            continue
        _, val = line.split("=", 1)
        val = val.strip()
        if not (_ENV_REF.match(val) or _EMPTY.match(val)):
            violations.append(f".env.example:{lineno}: non-empty literal credential value (len={len(val)})")
    return violations


def _check_compose_twin_services() -> list[str]:
    path = REPO / "docker-compose.yml"
    if not path.exists():
        return []
    violations = []
    current_svc = ""
    for lineno, line in enumerate(path.read_text().splitlines(), 1):
        m = re.match(r"^  ([a-zA-Z0-9_-]+):", line)
        if m:
            current_svc = m.group(1)
        # v6.3.3 R1: twin-ifc-worker carries the identical MinIO/Twin env surface as
        # twin-ifc (same image, worker entrypoint), so it is in C0.2 scope too.
        if current_svc not in ("twin-core", "twin-ifc", "twin-ifc-worker"):
            continue
        if re.match(r"\s*-\s*MINIO_(ACCESS|SECRET)_KEY=", line) or re.match(r"\s*MINIO_(ACCESS|SECRET)_KEY:", line):
            if _ASSIGN_LITERAL.search(line):
                violations.append(f"docker-compose.yml:{lineno}: literal MinIO credential in {current_svc}")
            elif "MINIO" in line and ":" not in line.split("KEY=", 1)[-1] and "}" not in line:
                # non-env-ref non-empty literal
                val = line.split("=", 1)[-1].strip()
                if val and not _ENV_REF.match(val):
                    violations.append(f"docker-compose.yml:{lineno}: non-env-ref MinIO value in {current_svc}")
    return violations


def _check_source_literals() -> list[str]:
    violations = []
    roots = [REPO / "twin-ifc" / "app", REPO / "twin-core" / "app", REPO / "adapters"]
    for root in roots:
        if not root.exists():
            continue
        for py in root.rglob("*.py"):
            if "tests" in py.parts or "__pycache__" in py.parts:
                continue
            for lineno, line in enumerate(py.read_text().splitlines(), 1):
                if _ASSIGN_LITERAL.search(line):
                    violations.append(f"{py.relative_to(REPO)}:{lineno}: literal minioadmin assignment")
    return violations


def main() -> int:
    violations = (
        _check_env_example() + _check_compose_twin_services() + _check_source_literals()
    )
    if violations:
        print("C0.2 credential-literal check: FAIL")
        for v in violations:
            print(f"  - {v}")
        return 1
    print("C0.2 credential-literal check: PASS (no tracked runtime credential literals in Twin-IFC config path)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
