"""Exercise account and case ownership without reading database credentials."""

import argparse
import secrets
from uuid import uuid4

import httpx


def run(base_url):
    with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as client:
        def request(method, path, *, token=None, expected=200, **options):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = client.request(method, path, headers=headers, **options)
            assert response.status_code == expected, (method, path, response.status_code)
            return response

        def register():
            credentials = {
                "email": f"phase2-check-{uuid4().hex[:12]}@example.com",
                "password": secrets.token_urlsafe(18),
            }
            session = request("POST", "/auth/register", expected=201, json={"name": "Synthetic Test", **credentials}).json()
            return credentials, session["access_token"]

        credentials, owner = register()
        _, other = register()
        rejected = request("POST", "/auth/register", expected=422, json={
            "email": "bad-input@example.com", "name": "Synthetic", "password": "short123",
        })
        assert "short123" not in rejected.text
        request("POST", "/auth/register", expected=409, json={"name": "Synthetic Test", **credentials})
        request("POST", "/auth/login", expected=401, json={**credentials, "password": "incorrect-secret"})
        account = request("GET", "/auth/me", token=owner).json()
        assert account["email"] == credentials["email"] and "password_hash" not in account
        request("GET", "/cases", expected=401)

        incident = {
            "fraud_type": "card",
            "outcome": "approved",
            "amount": "570.00",
            "description": "Synthetic account test for a card case.",
        }
        owned = request("POST", "/cases", token=owner, expected=201, json=incident).json()
        guest = request("POST", "/cases", expected=201, json=incident).json()
        owned_path = f"/cases/{owned['id']}"
        guest_path = f"/cases/{guest['id']}"
        guest_token = guest["access_token"]
        assert "access_token" not in owned
        assert {case["id"] for case in request("GET", "/cases", token=owner).json()} == {owned["id"]}
        assert request("GET", "/cases", token=other).json() == []
        request("GET", owned_path, expected=401)
        request("GET", owned_path, token=other, expected=404)
        request("GET", owned_path + "/evidence-index.pdf", token=other, expected=404)
        request("GET", guest_path, token=guest_token)
        request("GET", guest_path, token=owner, expected=404)

        payload = {"cases": [{"id": guest["id"], "token": guest_token}]}
        claim = request("POST", "/auth/claim-cases", token=owner, json=payload).json()
        assert claim["claimed"] == [guest["id"]]
        assert request("POST", "/auth/claim-cases", token=other, json=payload).json()["claimed"] == []
        request("GET", guest_path, token=guest_token, expected=401)
        request("GET", guest_path, token=owner)

        request("POST", "/auth/logout", token=owner, expected=204)
        request("GET", "/auth/me", token=owner, expected=401)
        request("GET", owned_path, token=owner, expected=401)

    with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as new_browser:
        response = new_browser.post("/auth/login", json=credentials)
        response.raise_for_status()
        token = response.json()["access_token"]
        response = new_browser.get("/cases", headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        assert {case["id"] for case in response.json()} == {owned["id"], guest["id"]}
    print("Passed: sign-up, validation, login, logout, case isolation, guest case transfer, and reopening from a fresh session.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5181/api")
    run(parser.parse_args().base_url)
