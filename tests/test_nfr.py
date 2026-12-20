"""Run the Phase 2 regressions and authenticated journey under coverage."""

from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
import hashlib
from io import StringIO
import logging
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest

import check_accounts
import check_r3
import check_r4
from check_transaction_screenshots import image_file
from runtime import ROOT, configure_isolated_app, disposable_database, serve_api


@pytest.fixture(scope="module")
def isolated_app():
    with disposable_database(check_r4.connection_url()) as url:
        with pytest.MonkeyPatch.context() as environment:
            for name in ("PHASE2_DATABASE_URL", "PHASE2_EVIDENCE_KEY"):
                environment.delenv(name, raising=False)
            configure_isolated_app(url)
            environment.setenv("PHASE2_LIMIT_WINDOW_SECONDS", "60")
            environment.setenv("PHASE2_LIMIT_REGISTER", "100")
            environment.setenv("PHASE2_LIMIT_LOGIN", "100")
            environment.setenv("PHASE2_LIMIT_DOWNLOAD", "100")
            environment.setenv("PHASE2_LIMIT_UPLOAD", "100")
            from main import app
            yield app


@pytest.fixture(scope="module")
def base_url(isolated_app):
    with serve_api(isolated_app) as url:
        yield url


@pytest.mark.parametrize("outcome,target", [("approved", "contact"), ("unrecognized", "contact"), ("no_loss", "secure")])
def test_guidance_deadlines(outcome, target):
    from guidance import plan
    opened = datetime(2026, 12, 20, tzinfo=timezone.utc)
    steps = plan({"fraud_type": "upi", "outcome": outcome}, opened)
    assert steps[0]["id"] == target
    assert [(step["due_at"] - opened).total_seconds() for step in steps] == [0, 0, 7200, 86400]


def test_reference_requires_labeled_identifier():
    from transaction_extract import parse_fields
    result = parse_fields("Amount: INR 125.50\nAccount number: 123456789012")
    assert result["amount"] == "125.50"
    assert result["utr"] is None


def test_account_regression(base_url):
    check_accounts.run(base_url)


def test_r3_regression(base_url):
    check_r3.verify(base_url)


def run_regression(script, base_url, name, *options):
    subprocess.run([
        sys.executable, str(ROOT / "tests" / script), "--base-url", base_url,
        "--output-dir", str(ROOT / ".local" / "nfr" / name), *options,
    ], cwd=ROOT, check=True)


def test_r1_r2_guidance_and_ocr_benchmark(base_url):
    run_regression("check_mc2.py", base_url, "ocr-benchmark", "--seed", "20261220")


def test_screenshot_and_rescan_regression(base_url):
    run_regression("check_transaction_screenshots.py", base_url, "screenshots")


def test_authenticated_case_journey(base_url):
    with httpx.Client(base_url=base_url, trust_env=False, timeout=55) as client:
        def request(method, path, status=200, **kwargs):
            response = client.request(method, path, **kwargs)
            assert response.status_code == status, (method, path, response.status_code)
            return response

        credentials = {"email": f"nfr-{uuid4().hex}@example.com", "password": secrets.token_urlsafe(24)}
        account = request("POST", "/auth/register", 201, json={"name": "Synthetic NFR Victim", **credentials}).json()["account"]
        request("POST", "/auth/login", 401, json={**credentials, "password": secrets.token_urlsafe(24)})
        login = request("POST", "/auth/login", json={**credentials, "email": credentials["email"].upper()}).json()
        client.headers["Authorization"] = "Bearer " + login["access_token"]
        assert request("GET", "/auth/me").json() == account
        case = request("POST", "/cases", 201, json={"fraud_type": "upi", "outcome": "approved",
            "description": "Fictional transfer for the authenticated NFR workflow."}).json()
        path = f"/cases/{case['id']}"
        original = image_file(["Synthetic receipt", "UTR: 123450000001", "Amount: INR 250.00"], "PNG")
        evidence = request("POST", path + "/evidence", 201,
                           files={"file": ("nfr-receipt.png", original, "image/png")}).json()["evidence"][0]
        assert evidence["sha256"] == hashlib.sha256(original).hexdigest()
        assert datetime.fromisoformat(evidence["uploaded_at"]).utcoffset() is not None
        assert evidence["ocr"]["fields"]["utr"] == "123450000001"
        assert request("GET", path + "/evidence/" + evidence["id"]).content == original
        assert request("GET", path).json()["evidence"][0]["uploaded_at"] == evidence["uploaded_at"]
        activity = request("POST", path + "/follow-ups", 201,
                           json={"text": "Check the fictional bank response.", "due_on": date.today().isoformat()}).json()
        follow_up = next(item for item in activity if item["kind"] == "follow_up")
        request("PATCH", f"{path}/follow-ups/{follow_up['id']}", json={"completed": True})
        for state in ("in_progress", "closed"):
            request("PATCH", path + "/tracking", json={"status": state})
        assert request("GET", path).json()["status"] == "closed"
        history = request("GET", path + "/activity").json()
        assert any(item["text"] == "Status changed to Closed" for item in history)
        assert any(item["id"] == follow_up["id"] and item["completed_at"] for item in history)


def test_deductions_stay_on_the_original_case(base_url):
    with httpx.Client(base_url=base_url, trust_env=False, timeout=30) as client:
        first = {"amount": "175.00", "transaction_date": (date.today() - timedelta(days=2)).isoformat(), "utr": "DEMO-DEBIT-1"}
        second = {"amount": "90.50", "transaction_date": (date.today() - timedelta(days=1)).isoformat(), "utr": "DEMO-DEBIT-2"}
        report = {"fraud_type": "upi", "outcome": "approved", "amount": "750.00", "utr": "DEMO-ORIGINAL",
                  "description": "Fictional repeated UPI deductions for the existing case.",
                  "additional_deductions": [first]}
        created = client.post("/cases", json=report)
        assert created.status_code == 201
        case = created.json()
        path = f"/cases/{case['id']}"
        deduction_path = path + "/deductions/" + str(uuid4())
        headers = {"Authorization": "Bearer " + case["access_token"]}
        acknowledgement = client.put(path + "/complaints/bank/submission", headers=headers,
                                     json={"reference": "BANK-TEST-001", "received_on": first["transaction_date"]})
        assert acknowledgement.status_code == 200
        assert client.put(deduction_path, json=second).status_code == 401
        for _ in range(2):
            assert client.put(deduction_path, headers=headers, json=second).status_code == 200
        assert client.put(deduction_path, headers=headers, json={**second, "amount": "99"}).status_code == 409
        assert client.put(path + "/deductions/" + str(uuid4()), headers=headers, json=first).status_code == 409
        assert client.put(path + "/deductions/" + str(uuid4()), headers=headers,
                          json={**second, "transaction_date": "2099-01-01"}).status_code == 422
        reopened = client.get(path, headers=headers).json()
        assert reopened["draft"] == case["draft"]
        assert reopened["incident"]["amount"] == "750.00"
        assert reopened["incident"]["utr"] == "DEMO-ORIGINAL"
        assert [{key: debit[key] for key in first} for debit in reopened["incident"]["additional_deductions"]] == [first, second]
        assert client.get(path + "/complaints", headers=headers).json() == [acknowledgement.json()]


def test_complaint_channels_and_authority_practice(base_url):
    import main

    with httpx.Client(base_url=base_url, trust_env=False, timeout=55) as client, ExitStack() as cleanup:
        def request(method, path, status=200, token=None, payload=None):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = client.request(method, path, json=payload, headers=headers)
            assert response.status_code == status, (method, path, response.status_code)
            return response.json()

        def signup(name, domain="example.com"):
            return request("POST", "/auth/register", 201, payload={
                "name": name, "email": f"{name}-{uuid4().hex}@{domain}", "password": secrets.token_urlsafe(24),
            })

        victim = signup("victim")["access_token"]
        other = signup("other")["access_token"]
        admin = signup("admin")

        def set_admin_role(role):
            with main.connect() as db:
                db.execute("UPDATE fintrace_phase2.accounts SET role = %s WHERE id = %s", (role, admin["account"]["id"]))

        cleanup.callback(set_admin_role, "victim")
        set_admin_role("admin")

        practice = {}
        inbox = {}
        for channel in ("bank", "cybercrime", "rbi"):
            user = signup(channel, "fintrace.example.com")
            assert user["account"]["role"] == "victim"
            role = request("PATCH", f"/admin/users/{user['account']['id']}/role",
                           token=admin["access_token"], payload={"role": channel + "_demo"})
            assert role["role"] == channel + "_demo"
            inbox[channel] = user["access_token"]
            practice[channel] = request("POST", f"/authority-practice/{channel}", 201, token=victim)
            assert set(practice[channel]) == {"id", "channel", "outcome", "created_at", "replied_at"}

        case = request("POST", "/cases", 201, token=victim, payload={
            "fraud_type": "upi", "outcome": "approved", "description": "A fictional UPI transfer for complaint testing.",
        })
        case_path = f"/cases/{case['id']}"
        bank_path = case_path + "/complaints/bank"
        today = datetime.now(timezone.utc).date().isoformat()
        reply = {"outcome": "unresolved", "received_on": today}
        request("PUT", bank_path + "/reply", 422, token=victim, payload=reply)
        for channel, reference in {"bank": "BANK-TEST-001", "cybercrime": "POLICE-TEST-001", "rbi": "RBI-TEST-001"}.items():
            request("PUT", f"{case_path}/complaints/{channel}/submission", token=victim,
                    payload={"reference": reference, "received_on": today})
        for _ in range(2):
            assert request("PUT", bank_path + "/reply", token=victim, payload=reply)["outcome"] == "unresolved"
        assert request("GET", case_path + "/activity", token=victim)[0]["reference"] == "BANK-TEST-001"
        assert len(request("GET", case_path + "/activity", token=victim)) == 1
        request("GET", case_path + "/complaints", 404, token=other)
        assert request("GET", "/authority-practice", token=other) == []
        for channel, token in inbox.items():
            queue = request("GET", "/authority-practice", token=token)
            assert queue == [practice[channel]]
            request("GET", case_path, 403, token=token)
            request("GET", case_path + "/complaints", 403, token=token)
            update = f"/authority-practice/{practice[channel]['id']}/reply"
            wrong = "cybercrime" if channel == "bank" else "bank"
            request("PUT", update, 404, token=inbox[wrong], payload={"outcome": "resolved"})
            request("PUT", update, 403, token=victim, payload={"outcome": "resolved"})
            request("PUT", update, token=token, payload={"outcome": "more_information"})
        assert {item["outcome"] for item in request("GET", "/authority-practice", token=victim)} == {"more_information"}
        assert {row["channel"]: row["outcome"] for row in request("GET", case_path + "/complaints", token=victim)} == {
            "bank": "unresolved", "cybercrime": None, "rbi": None,
        }


def test_r4_security_scenarios(isolated_app):
    import accounts
    import main
    import protection
    log = StringIO()
    handler = logging.StreamHandler(log)
    previous = protection.LIMITS.copy(), protection.WINDOW_SECONDS
    logging.getLogger().addHandler(handler)
    try:
        with TestClient(isolated_app, raise_server_exceptions=False) as api:
            passed = check_r4.run_tests(main, api, protection, accounts, main.DATABASE_URL, log)
        assert len(passed) == 54
    finally:
        logging.getLogger().removeHandler(handler)
        protection.LIMITS, protection.WINDOW_SECONDS = previous


def test_frontend_case_insights():
    subprocess.run(["node", "frontend/check-tracking.mjs"], cwd=ROOT, check=True)


@pytest.fixture
def vault_config_dir():
    parent = ROOT / ".local"
    parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="vault-key-check-", dir=parent) as path:
        yield Path(path)


def test_evidence_key_migrates_existing_secret(vault_config_dir):
    from cryptography.fernet import Fernet
    from evidence_key_setup import dotenv_key, prepare_key

    key = Fernet.generate_key().decode()
    legacy = vault_config_dir / ".local" / "evidence.key"
    legacy.parent.mkdir()
    legacy.write_text(key)
    dotenv = vault_config_dir / ".env"
    dotenv.write_text("PHASE2_LIMIT_LOGIN=5\nPHASE2_EVIDENCE_KEY=\n")
    prepare_key(vault_config_dir)
    assert dotenv_key(dotenv.read_text()) == key
    assert "PHASE2_LIMIT_LOGIN=5" in dotenv.read_text()
    assert not legacy.exists()
    prepare_key(vault_config_dir)
    assert dotenv_key(dotenv.read_text()) == key


def test_evidence_key_refuses_unsafe_replacement(vault_config_dir, monkeypatch):
    from cryptography.fernet import Fernet
    import evidence_key_setup

    monkeypatch.setattr(evidence_key_setup, "evidence_exists", lambda url: True)
    with pytest.raises(ValueError, match="original PHASE2_EVIDENCE_KEY"):
        evidence_key_setup.prepare_key(vault_config_dir, database_url="postgresql://test")
    legacy = vault_config_dir / ".local" / "evidence.key"
    legacy.write_bytes(Fernet.generate_key())
    with pytest.raises(ValueError, match="differs"):
        evidence_key_setup.prepare_key(vault_config_dir, configured=Fernet.generate_key().decode())
    assert legacy.exists() and not (vault_config_dir / ".env").exists()


def test_fraud_suggestion_is_optional_and_does_not_create_a_case(base_url):
    path = "/fraud-type/suggest"
    with httpx.Client(base_url=base_url, trust_env=False, timeout=10) as client:
        credentials = {"email": f"ml-{uuid4().hex}@example.com", "password": secrets.token_urlsafe(24)}
        session = client.post("/auth/register", json={"name": "Fictional Tester", **credentials}).raise_for_status().json()
        client.headers["Authorization"] = "Bearer " + session["access_token"]
        suggestion = client.post(path, json={"description":
            "Someone sent me a fake refund request and I approved it in my payment app."}).raise_for_status()
        assert suggestion.json()["fraud_type"] == "upi"
        assert suggestion.headers["cache-control"] == "no-store"
        assert client.get("/cases").raise_for_status().json() == []
        for description, reason in (("My balance looks wrong and I am not sure what happened.", "unclear"),
                                    ("నా బ్యాంకు ఖాతాలో నాకు తెలియని చెల్లింపు కనిపించింది.", "language")):
            response = client.post(path, json={"description": description}).raise_for_status().json()
            assert response["fraud_type"] is None and response["reason"] == reason
        assert client.post(path, json={"description": "short"}).status_code == 422
        assert client.post(path, json={"description": "I entered my OTP: 123456"}).status_code == 422
