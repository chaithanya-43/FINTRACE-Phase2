"""Benchmark a production build against a disposable, populated Phase 2 database."""

import argparse
from contextlib import contextmanager
from datetime import date
import json
import os
import secrets
import socket
import subprocess
from urllib.parse import urlsplit

import httpx

from check_r4 import connection_url
from check_transaction_screenshots import image_file
from runtime import ROOT, configure_isolated_app, disposable_database, serve_api, wait_for_http


def seed_demo(base_url, database):
    from bootstrap_admin import bootstrap

    def actor(client, name):
        credentials = {"email": f"{name}@example.com", "password": secrets.token_urlsafe(24)}
        registration = client.post("/auth/register", json={"name": name, **credentials}).raise_for_status()
        return credentials, registration.json()

    with httpx.Client(base_url=base_url, trust_env=False, timeout=55) as client:
        _, victim = actor(client, "nfr-perf-victim")
        admin_credentials, _ = actor(client, "nfr-perf-admin")
        headers = {"Authorization": "Bearer " + victim["access_token"]}
        bootstrap(database, admin_credentials["email"])
        admin = client.post("/auth/login", json=admin_credentials).raise_for_status().json()
        for index in range(12):
            case = client.post("/cases", headers=headers, json={
                "fraud_type": "upi", "outcome": "approved", "amount": "250.00",
                "description": f"Fictional UPI performance fixture {index + 1}.",
            }).raise_for_status().json()
            client.patch(f"/cases/{case['id']}/tracking", headers=headers, json={
                "payee": f"Sample Merchant {index % 3}", "app_name": "Demo UPI",
            }).raise_for_status()
        case_id = case["id"]
        evidence = image_file(["Synthetic payment receipt", "UTR: 181234500022", "Amount: INR 250.00"], "PNG")
        client.post(f"/cases/{case_id}/evidence", headers=headers, files={
            "file": ("performance-receipt.png", evidence, "image/png"),
        }).raise_for_status()
        client.post(f"/cases/{case_id}/follow-ups", headers=headers, json={
            "text": "Review the fictional bank response.", "due_on": date.today().isoformat(),
        }).raise_for_status()
        return {"victim": victim, "admin": admin, "caseCode": case_id[:8].upper()}


@contextmanager
def preview(api_url):
    frontend = ROOT / "frontend"
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    subprocess.run(["node", str(vite), "build"], cwd=frontend, check=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with subprocess.Popen(
        ["node", str(vite), "preview", "--port", str(port)], cwd=frontend,
        env={**os.environ, "PHASE2_API_PORT": str(urlsplit(api_url).port)},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        try:
            wait_for_http(url + "/api/health")
            yield url
        finally:
            if process.poll() is None:
                process.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=10)
    args = parser.parse_args()
    if args.samples < 5:
        parser.error("Use at least five samples per view.")
    with disposable_database(connection_url()) as database:
        configure_isolated_app(database)
        import main as backend

        with serve_api(backend.app) as api_url:
            fixtures = seed_demo(api_url, database)
            with preview(api_url) as web_url:
                subprocess.run(
                    ["node", "frontend/check-performance.mjs"], cwd=ROOT, check=True,
                    input=json.dumps({**fixtures, "url": web_url, "samples": args.samples}), text=True,
                )


if __name__ == "__main__":
    main()
