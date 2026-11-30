#!/usr/bin/env python3
"""
POST-W3 INFRA-1/2 — safe migration of an EXISTING mongodb data volume to --auth.

Why this script exists
----------------------
The mongo docker image only auto-creates the MONGO_INITDB_ROOT_* user on an
EMPTY data dir (first init). The Arish deployment's mongodb binds a persistent
host volume (docker-compose ./data-node:/data/db) that has been running with
--noauth for months and therefore contains NO users. Flipping the container to
--auth without first provisioning a root/admin user would lock out every
consumer (LibreChat api, ff-app, tfp-app, ff-worker, bom-boq-worker-vlm,
bifrost-seed, llm-gateway). This script provisions that user idempotently
against the RUNNING --noauth mongod, so the subsequent `--auth` redeploy works.

Prerequisite / ordering
-----------------------
1. Run this script while the current mongodb container is still running
   (--noauth). It reads MONGO_INITDB_ROOT_USERNAME / MONGO_INITDB_ROOT_PASSWORD
   from the environment or .env and creates the user in the `admin` database
   with the `root` role.
2. Add MONGO_INITDB_ROOT_USERNAME / MONGO_INITDB_ROOT_PASSWORD to the runtime
   .env (required — docker-compose now interpolates them fail-closed with :?).
3. Redeploy: docker compose up -d mongodb  -> now starts with --auth.
4. Verify: unauthenticated mongosh must be rejected; authenticated access must
   work (see P2-T4/T5).

Safety
------
- Never point this at an --auth instance you cannot already log into (the
  createUser would fail harmlessly with an auth error, not corrupt data).
- Idempotent: if the user already exists, it exits 0 with a notice.
"""
import os
import subprocess
import sys


def load_env_file(path=".env"):
    env = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main():
    env = load_env_file()
    user = os.environ.get("MONGO_INITDB_ROOT_USERNAME") or env.get(
        "MONGO_INITDB_ROOT_USERNAME"
    )
    pwd = os.environ.get("MONGO_INITDB_ROOT_PASSWORD") or env.get(
        "MONGO_INITDB_ROOT_PASSWORD"
    )
    if not user or not pwd:
        sys.exit(
            "MONGO_INITDB_ROOT_USERNAME and MONGO_INITDB_ROOT_PASSWORD must be "
            "set (env or .env) before provisioning the admin user."
        )

    # Run inside the running chat-mongodb container (host volume container).
    # Uses the mongo shell against the local mongod (--noauth still active).
    js = (
        f"const u = {user!r};"
        f"const p = {pwd!r};"
        "const db = db.getSiblingDB('admin');"
        "const existing = db.getUser(u);"
        "if (existing) {"
        "  print('admin user already exists: ' + u);"
        "  quit(0);"
        "}"
        "db.createUser({ user: u, pwd: p, roles: [{ role: 'root', db: 'admin' }] });"
        "print('admin user created: ' + u);"
    )
    cmd = ["docker", "exec", "-i", "chat-mongodb", "mongosh", "--quiet", "--eval", js]
    print("Running:", " ".join(cmd[:4]), "...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if result.returncode != 0:
        sys.exit(f"provisioning failed (exit {result.returncode})")
    print("Migration ready: mongodb can now be redeployed with --auth.")


if __name__ == "__main__":
    main()
