"""Exercise the R3 workflow against the running Phase 2 app using fictional data."""
import argparse
from datetime import date
import secrets
from uuid import uuid4

import httpx


def verify(base_url):
    with httpx.Client(base_url=base_url, timeout=20, trust_env=False) as client:
        def request(method, path, token=None, expected=200, **kwargs):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = client.request(method, path, headers=headers, **kwargs)
            assert response.status_code == expected, (method, path, response.status_code)
            return response.json()

        def register():
            return request("POST", "/auth/register", expected=201, json={
                "name": "R3 synthetic tester", "email": f"r3-{uuid4().hex}@example.com",
                "password": secrets.token_urlsafe(18),
            })["access_token"]

        owner, other = register(), register()
        report = {
            "fraud_type": "upi", "outcome": "approved", "amount": "2500.00",
            "description": "Synthetic R3 walkthrough using a fictional UPI payment.",
        }
        case = request("POST", "/cases", owner, 201, json=report)
        second = request("POST", "/cases", owner, 201, json=report)
        path = f"/cases/{case['id']}"
        second_path = f"/cases/{second['id']}"
        assert case["status"] == "open"
        request("PATCH", path + "/tracking", owner, json={
            "status": "awaiting_response", "payee": "Demo Payee", "app_name": "Demo UPI",
        })
        request("PATCH", second_path + "/tracking", owner, json={
            "payee": "demo  payee", "app_name": "demo upi",
        })
        due = date.today().isoformat()
        activity = request("POST", path + "/follow-ups", owner, 201, json={
            "due_on": due, "text": "Ask the bank for an update.",
        })
        follow_up = next(item for item in activity if item["kind"] == "follow_up")
        assert next(item for item in request("GET", "/cases", owner) if item["id"] == case["id"])["next_follow_up"] == due
        request("PATCH", second_path + f"/follow-ups/{follow_up['id']}", owner, 404, json={"completed": True})
        for source, received in (("bank", "2026-01-02"), ("police", "2026-01-03")):
            request("POST", path + "/replies", owner, 201, json={
                "source": source, "received_on": received, "text": f"Fictional {source} acknowledged the report.",
                "reference": f"DEMO-{source.upper()}",
            })
        request("POST", path + "/replies", owner, 422, json={
            "source": "bank", "received_on": "2999-01-01", "text": "Future response.",
        })
        request("PATCH", path + f"/follow-ups/{follow_up['id']}", owner, json={"completed": True})
        request("PATCH", path + "/tracking", owner, json={"status": "closed"})
        reopened = request("GET", path, owner)
        assert reopened["status"] == "closed" and reopened["payee"] == "Demo Payee"
        summary = request("GET", "/cases", owner)
        assert next(item for item in summary if item["id"] == case["id"])["next_follow_up"] is None
        assert [item["status"] for item in summary].count("open") == 1
        history = request("GET", path + "/activity", owner)
        assert [item["kind"] for item in history if item["kind"] in {"bank", "police"}] == ["police", "bank"]
        assert {item["text"] for item in history if item["kind"] == "status"} == {
            "Status changed to Awaiting response", "Status changed to Closed",
        }
        assert next(item for item in history if item["id"] == follow_up["id"])["completed_at"]
        assert request("GET", "/cases", other) == []
        request("GET", path + "/activity", other, 404)
        request("PATCH", path + "/tracking", other, 404, json={"status": "open"})
        guest = request("POST", "/cases", expected=201, json=report)
        browser_case = {"id": guest["id"], "token": guest["access_token"]}
        assert request("POST", "/cases/browser", json={"cases": [browser_case]})[0]["id"] == guest["id"]
        assert request("POST", "/cases/browser", json={"cases": [{**browser_case, "token": secrets.token_urlsafe(32)}]}) == []
    print("R3 passed: lifecycle, follow-ups, dated bank/police responses, persisted closure, and case isolation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5181/api")
    verify(parser.parse_args().base_url)
