"""Verify R4 in a new PostgreSQL database, using the FastAPI app and fictional users."""
import argparse
import hashlib
from io import BytesIO, StringIO
import json
import logging
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
from time import sleep
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
import psycopg
import httpx
from psycopg import sql
from psycopg.conninfo import make_conninfo


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def connection_url():
    configured = os.getenv("PHASE2_TEST_DATABASE_URL") or os.getenv("PHASE2_DATABASE_URL")
    for path, name in ((ROOT / ".env", "PHASE2_DATABASE_URL"),):
        if not configured and path.is_file():
            match = re.search(rf"(?m)^{name}\s*=([^\r\n]+)", path.read_text(encoding="utf-8-sig"))
            if match:
                configured = match[1].strip().strip("\"'")
    if not configured:
        raise RuntimeError("Set PHASE2_TEST_DATABASE_URL to a PostgreSQL role allowed to create disposable databases.")
    return configured.replace("postgresql+psycopg://", "postgresql://", 1).replace("@localhost:", "@127.0.0.1:")


def run_tests(app, api, protection, accounts, url, logger_output):
    from bootstrap_admin import bootstrap

    passed = []

    def check(number, condition):
        assert condition, f"TC-R4-{number:03d} failed"
        passed.append(f"TC-R4-{number:03d}")

    def call(method, path, token=None, **options):
        headers = options.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return api.request(method, "/api" + path, headers=headers, **options)

    passwords = {}

    def register(name):
        email = f"{name}.test@fintrace.example.com"
        passwords[email] = secrets.token_urlsafe(24)
        result = call("POST", "/auth/register", json={"name": name, "email": email, "password": passwords[email]})
        assert result.status_code == 201, result.status_code
        return email, result.json()["account"]["id"]

    def signin(email):
        return call("POST", "/auth/login", json={"email": email, "password": passwords[email]})

    for bucket in protection.LIMITS:
        protection.LIMITS[bucket] = 1000
    victim_email, victim_id = register("victim")
    helper_email, helper_id = register("helper")
    admin_email, admin_id = register("admin")
    other_email, _ = register("other-victim")
    bootstrap(url, admin_email)
    admin_session = signin(admin_email)
    check(3, admin_session.status_code == 200 and admin_session.json()["account"]["role"] == "admin")
    admin = admin_session.json()["access_token"]
    grant = call("PATCH", f"/admin/users/{helper_id}/role", admin, json={"role": "helper"})
    assert grant.status_code == 200
    victim_session, helper_session = signin(victim_email), signin(helper_email)
    check(1, victim_session.status_code == 200 and victim_session.json()["account"]["role"] == "victim")
    check(2, helper_session.status_code == 200 and helper_session.json()["account"]["role"] == "helper")
    victim, helper = victim_session.json()["access_token"], helper_session.json()["access_token"]
    other = signin(other_email).json()["access_token"]
    invalid_password = "Test-invalid-" + secrets.token_hex(8)
    check(4, call("POST", "/auth/login", json={"email": victim_email, "password": invalid_password}).status_code == 401)
    check(5, call("GET", "/admin/audit").status_code == 401)
    expired = signin(victim_email).json()["access_token"]
    with app.connect() as db:
        db.execute("UPDATE fintrace_phase2.sessions SET expires_at = now() - interval '1 second' WHERE token_hash = %s",
                   (accounts.fingerprint(expired),))
    check(6, call("GET", "/auth/me", expired).status_code == 401)
    check(7, call("GET", "/auth/me", victim + "x").status_code == 401)
    check(8, call("POST", "/auth/register", json={
        "email": "role.test@fintrace.example.com", "name": "Role", "password": invalid_password, "role": "admin",
    }).status_code == 422)

    incident = {"fraud_type": "upi", "outcome": "approved", "amount": "400.00",
                "description": "Fictional R4 verification case."}
    case = call("POST", "/cases", victim, json=incident).json()
    case_id = case["id"]
    path = f"/cases/{case_id}"
    check(9, call("GET", path, victim).status_code == 200)
    check(10, call("GET", path, other).status_code == 404)
    check(11, call("GET", "/admin/users", victim).status_code == 403)
    check(13, call("GET", path, helper).status_code == 404)
    assignment_path = f"/admin/cases/{case_id}/helper"
    assert call("PUT", assignment_path, admin, json={"helper_id": helper_id, "evidence_access": "true"}).status_code == 422
    assert call("PUT", assignment_path, admin, json={"helper_id": helper_id, "evidence_access": False}).status_code == 200
    check(12, call("GET", path, helper).status_code == 200 and call("GET", "/cases", helper).json()[0]["id"] == case_id)
    check(14, call("PATCH", f"/admin/users/{victim_id}/role", helper, json={"role": "admin"}).status_code == 403)
    check(15, call("GET", "/admin/audit", admin).status_code == 200)
    check(16, call("GET", "/admin/audit", victim).status_code == 403)
    check(17, call("GET", "/admin/audit", helper).status_code == 403)
    check(19, call("PATCH", path + "/tracking", helper, json={"status": "closed"}).status_code == 403
          and call("PATCH", path + "/tracking", other, json={"status": "closed"}).status_code == 404)
    assert call("POST", path + "/helper-notes", helper, json={"text": "Fictional assistance note."}).status_code == 201

    check(20, call("POST", "/auth/login", json={"email": "invalid", "password": invalid_password}).status_code == 422)
    check(21, call("POST", "/cases", victim, json={**incident, "amount": "-1"}).status_code == 422)
    check(22, call("POST", "/cases", victim, json={"outcome": "approved"}).status_code == 422)
    evidence_path = path + "/evidence"
    output = BytesIO()
    Image.new("RGB", (80, 40), "white").save(output, format="PNG")
    original = output.getvalue()
    files = {"file": ("synthetic.png", original, "image/png")}
    check(23, call("POST", evidence_path, victim, files={"file": ("bad.png", b"bad", "image/png")}).status_code == 415
          and call("POST", evidence_path, victim, files={"file": ("empty.png", b"", "image/png")}).status_code == 415
          and call("POST", evidence_path, victim, files={"file": ("damaged.png", b"\x89PNG\r\n\x1a\ninvalid", "image/png")}).status_code == 415)
    check(24, call("POST", evidence_path, victim, files={"file": ("large.png", bytes(6 * 1024 * 1024), "image/png")}).status_code == 413)
    check(25, call("POST", "/auth/login", content=b"{broken", headers={"Content-Type": "application/json"}).status_code == 422)
    check(26, call("PATCH", path + "/tracking", victim, json={"status": "broken"}).status_code == 422)
    check(27, call("GET", "/cases/bad-id", victim).status_code == 422
          and call("GET", "/admin/audit?limit=101", admin).status_code == 422)
    uploaded = call("POST", evidence_path, victim, files=files)
    assert uploaded.status_code == 201, uploaded.status_code
    evidence = uploaded.json()["evidence"][0]
    file_path = f"{evidence_path}/{evidence['id']}"
    check(18, call("GET", file_path, helper).status_code == 403
          and call("GET", file_path, other).status_code == 404
          and call("GET", file_path, admin).status_code == 403
          and call("GET", file_path).status_code == 401
          and call("GET", path, helper).json()["evidence"] == [])
    assert call("PUT", assignment_path, admin, json={"helper_id": helper_id, "evidence_access": True}).status_code == 200
    authorized = call("GET", file_path, helper)
    assert authorized.status_code == 200 and authorized.content == original
    check(39, call("POST", evidence_path, helper, files=files).status_code == 403
          and call("GET", path + "/evidence-index.pdf", other).status_code == 404)
    check(40, hashlib.sha256(authorized.content).hexdigest() == evidence["sha256"])
    check(41, call("GET", path, victim).json()["evidence"][0]["uploaded_at"] == evidence["uploaded_at"])
    check(42, call("POST", evidence_path, victim, files={"file": ("../bad.png", original, "image/png")}).status_code == 422)
    assert call("PATCH", path + "/tracking", victim, json={"status": "in_progress"}).status_code == 200
    assert call("PATCH", path + "/tracking", victim, json={"status": "closed"}).status_code == 200

    with app.connect() as db:
        saved = db.execute("SELECT password_hash FROM fintrace_phase2.accounts WHERE id = %s", (victim_id,)).fetchone()
        ciphertext = db.execute("SELECT encrypted_bytes FROM fintrace_phase2.evidence WHERE id = %s", (evidence["id"],)).fetchone()["encrypted_bytes"]
        check(35, saved["password_hash"].startswith("$argon2id$") and accounts.PASSWORDS.verify(saved["password_hash"], passwords[victim_email]))
        assert original not in ciphertext and app.VAULT.decrypt(ciphertext) == original
    check(36, not any(key in victim_session.text for key in ("password_hash", passwords[victim_email])))
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    check(37, "PHASE2_EVIDENCE_KEY=\n" in example and ".env\n" in (ROOT / ".gitignore").read_text())
    markers = [*passwords.values(), invalid_password, victim, helper, admin]
    check(38, all(marker not in logger_output.getvalue() for marker in markers))

    with app.connect() as db:
        db.execute("DELETE FROM fintrace_phase2.rate_limits")
    protection.LIMITS.update(login=2, register=2, case_create=2, upload=2, download=2, admin=2)
    protection.WINDOW_SECONDS = 3600
    check(28, signin(victim_email).status_code == 200 and signin(victim_email).status_code == 200)
    limited = signin(victim_email)
    check(29, limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0)
    for _ in range(2):
        assert call("POST", "/cases", victim, json=incident).status_code == 201
        assert call("POST", evidence_path, victim, files={"file": ("invalid.png", b"bad", "image/png")}).status_code == 415
    check(30, call("POST", "/cases", victim, json=incident).status_code == 429)
    check(31, call("POST", evidence_path, victim, files=files).status_code == 429)
    check(33, call("POST", "/auth/login", headers={"X-Forwarded-For": "203.0.113.7"},
                   json={"email": victim_email, "password": passwords[victim_email]}).status_code == 429)
    limited_endpoints = [
        (201, lambda: call("POST", "/auth/register", json={"name": "Rate test",
            "email": f"r4-{uuid4().hex}@example.com", "password": invalid_password})),
        (200, lambda: call("GET", file_path, victim)),
        (200, lambda: call("GET", "/admin/audit", admin)),
    ]
    for expected, send in limited_endpoints:
        assert [send().status_code for _ in range(2)] == [expected, expected]
        denied = send()
        assert denied.status_code == 429 and int(denied.headers["Retry-After"]) > 0
    protection.LIMITS["admin"] = 1000
    protection.WINDOW_SECONDS = 2
    response = signin(victim_email)
    assert response.status_code == 200
    signin(victim_email)
    sleep(2.1)
    check(32, signin(victim_email).status_code == 200)
    check(34, call("GET", "/health").status_code == 200)

    audit = call("GET", "/admin/audit?limit=100", admin).json()["events"]
    actions = {row["action"] for row in audit}
    for key, action in {43: "login_succeeded", 44: "case_created", 45: "evidence_uploaded",
                        46: "case_status_changed", 47: "case_closed", 48: "user_role_changed"}.items():
        check(key, action in actions)
    check(49, any(row["actor_id"] == victim_id and row["happened_at"] and row["action"] == "case_created" for row in audit))
    check(50, call("GET", f"/admin/audit?action=case_created&user_id={victim_id}&limit=1", admin).json()["has_more"])
    check(51, call("GET", "/admin/audit", victim).status_code == 403)
    check(52, call("GET", "/admin/audit", helper).status_code == 403)
    guarded = False
    try:
        with app.connect() as db:
            db.execute("UPDATE fintrace_phase2.audit_events SET action = 'changed'")
    except psycopg.Error:
        guarded = True
    check(53, guarded and call("PATCH", "/admin/audit", victim, json={}).status_code == 405)
    check(54, all(marker not in json.dumps(audit) for marker in markers)
          and {"login_failed", "helper_assigned", "evidence_downloaded", "access_denied"} <= actions)
    assert len(set(passed)) == 54
    return sorted(passed)


def regressions(benchmark_summary=None):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}/api"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # All suites share one loopback IP and run back to back. The dedicated R4
    # scenarios exercise rate limiting separately with controlled thresholds.
    environment = {**os.environ, "PHASE2_LIMIT_REGISTER": "100", "PHASE2_LIMIT_LOGIN": "100"}
    with subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port),
         "--no-proxy-headers", "--no-access-log"],
        cwd=ROOT / "backend", creationflags=flags, env=environment,
    ) as server:
        try:
            with httpx.Client(timeout=1, trust_env=False) as client:
                for _ in range(40):
                    try:
                        if client.get(base_url + "/health").status_code == 200:
                            break
                    except httpx.RequestError:
                        sleep(.25)
                else:
                    raise RuntimeError("Isolated regression server did not become ready.")
            benchmark_options = ["--seed", "20261220", "--output-dir", ".local/r4-regression/mc2"]
            if benchmark_summary is not None:
                benchmark_options.extend(["--benchmark-summary", str(benchmark_summary)])
            suites = [
                ("check_accounts.py", []),
                ("check_r3.py", []),
                ("check_mc2.py", benchmark_options),
                ("check_transaction_screenshots.py", ["--output-dir", ".local/r4-regression/screenshots"]),
            ]
            for script, options in suites:
                subprocess.run([sys.executable, f"tests/{script}", "--base-url", base_url, *options], cwd=ROOT, check=True)
            print("All four R1–R3 and account regression suites passed on the isolated database.")
            (ROOT / ".local/r4-regression-results.json").write_text(
                json.dumps({"passed": [name for name, _ in suites], "isolated": True}, indent=2), encoding="utf-8")
        finally:
            server.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regression-only", action="store_true")
    parser.add_argument("--benchmark-summary", type=Path, help="Publish OCR metrics from the isolated regression run.")
    arguments = parser.parse_args()
    base = connection_url()
    name = f"fintrace_r4_{uuid4().hex}"
    output = ROOT / ".local" / "r4-test-results.json"
    output.parent.mkdir(exist_ok=True)
    with psycopg.connect(base, autocommit=True, connect_timeout=5) as controller:
        controller.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            url = make_conninfo(base, dbname=name)
            os.environ["PHASE2_DATABASE_URL"] = url
            os.environ["PHASE2_EVIDENCE_KEY"] = Fernet.generate_key().decode("ascii")
            if arguments.regression_only:
                regressions(arguments.benchmark_summary.resolve() if arguments.benchmark_summary else None)
                return
            import accounts
            import main as app
            import protection
            logger_output = StringIO()
            handler = logging.StreamHandler(logger_output)
            logging.getLogger().addHandler(handler)
            try:
                with TestClient(app.app, raise_server_exceptions=False) as api:
                    results = run_tests(app, api, protection, accounts, url, logger_output)
            finally:
                logging.getLogger().removeHandler(handler)
            additional = ["registration limit", "evidence download limit", "admin request limit"]
            output.write_text(json.dumps({"passed": results, "additional_checks": additional,
                                         "failed": [], "isolated": True}, indent=2), encoding="utf-8")
            print(f"Passed {len(results)} R4 scenarios and {len(additional)} additional rate-limit checks on a fresh PostgreSQL database.")
        finally:
            controller.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


if __name__ == "__main__":
    main()
