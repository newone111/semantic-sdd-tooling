#!/usr/bin/env python3
"""Create/update Keycloak test users with passwords via Admin API."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

KEYCLOAK_URL = os.environ.get("KEYCLOAK_ADMIN_URL", "http://localhost:8091")
REALM = os.environ.get("KEYCLOAK_REALM", "veqtoora")
ADMIN_USER = os.environ.get("KEYCLOAK_BOOTSTRAP_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get(
    "KEYCLOAK_BOOTSTRAP_ADMIN_PASSWORD", "change-me-keycloak-admin"
)

USERS = [
    {
        "email": os.environ.get(
            "VEQTOORA_GLOBAL_ADMIN_EMAIL", "admin@veqtoora.local"
        ),
        "password": os.environ.get("VEQTOORA_GLOBAL_ADMIN_INITIAL_PASSWORD", ""),
    },
    {
        "email": os.environ.get(
            "VEQTOORA_TEST_TENANT_ADMIN_EMAIL", "tenant-admin@test-org.local"
        ),
        "password": os.environ.get(
            "VEQTOORA_TEST_TENANT_ADMIN_INITIAL_PASSWORD", ""
        ),
    },
    {
        "email": os.environ.get(
            "VEQTOORA_TEST_RW_EMAIL", "rw-user@test-org.local"
        ),
        "password": os.environ.get("VEQTOORA_TEST_RW_INITIAL_PASSWORD", ""),
    },
    {
        "email": os.environ.get(
            "VEQTOORA_TEST_RO_EMAIL", "ro-user@test-org.local"
        ),
        "password": os.environ.get("VEQTOORA_TEST_RO_INITIAL_PASSWORD", ""),
    },
]


def _http_request(url, method="GET", data=None, headers=None, timeout=10):
    """Single sanctioned HTTP helper.

    Request construction and urlopen are colocated here so the B310 audit
    rule sees exactly one permitted URL access site in this module.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Disallowed URL scheme: {parsed.scheme}")
    try:
        req = urllib.request.Request(url, data=data, method=method)  # noqa: S310
        if headers:
            for key, value in headers.items():
                req.add_header(key, value)
        resp = urllib.request.urlopen(req, timeout=timeout)  # noqa: S310
        body = resp.read()
        status = resp.status
        resp.close()
        return status, body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_master_token():
    """Obtain an admin token from the master realm."""
    url = f"{KEYCLOAK_URL}/realms/master/protocol/openid-connect/token"
    payload = urllib.parse.urlencode({
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": ADMIN_USER,
        "password": ADMIN_PASS,
    }).encode()
    status, body = _http_request(
        url,
        method="POST",
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if status != 200:
        print(f"[fix-keycloak-users] ERROR obtaining master token: HTTP {status}")
        sys.exit(1)
    try:
        return json.loads(body)["access_token"]
    except (json.JSONDecodeError, KeyError) as exc:
        print(f"[fix-keycloak-users] ERROR parsing token response: {exc}")
        sys.exit(1)


def api_request(method, path, token, body=None):
    """Perform an authenticated request against the Keycloak Admin API."""
    url = f"{KEYCLOAK_URL}/admin/realms/{REALM}{path}"
    data = json.dumps(body).encode() if body else None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    status, resp_body = _http_request(url, method=method, data=data, headers=headers)
    if status >= 400:
        print(f"  HTTP {status} for {method} {path}: {resp_body.decode()[:200]}")
        raise RuntimeError(f"HTTP {status}")
    if resp_body:
        try:
            return json.loads(resp_body)
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"  JSON parse error for {method} {path}: {exc}")
            raise RuntimeError(f"Invalid JSON response from {path}") from exc
    return {}


def ensure_user(token, email, password):
    """Create user if missing and set password."""
    encoded = urllib.parse.quote(email)
    existing = api_request("GET", f"/users?username={encoded}", token)
    if isinstance(existing, list) and existing:
        uid = existing[0]["id"]
        print(f"  User {email}: EXISTS (id={uid[:8]}...)")
    else:
        result = api_request(
            "POST",
            "/users",
            token,
            {
                "username": email,
                "email": email,
                "enabled": True,
                "emailVerified": True,
            },
        )
        uid = result.get("id", "")
        if not uid:
            fetched = api_request("GET", f"/users?username={encoded}", token)
            if isinstance(fetched, list) and fetched:
                uid = fetched[0]["id"]
        print(f"  User {email}: CREATED (id={uid[:8]}...)")
    api_request(
        "PUT",
        f"/users/{uid}/reset-password",
        token,
        {
            "type": "password",
            "value": password,
            "temporary": False,
        },
    )
    print(f"  Password set for {email}")


if __name__ == "__main__":
    print("[fix-keycloak-users] Obtaining master token...")
    token = get_master_token()
    print(f"[fix-keycloak-users] Master token obtained ({len(token)} chars)")
    for u in USERS:
        if not u["password"]:
            print(f"  SKIP {u['email']}: no password env var set")
            continue
        try:
            ensure_user(token, u["email"], u["password"])
        except Exception as e:
            print(f"  FAILED {u['email']}: {e}")
    print("[fix-keycloak-users] Done.")
