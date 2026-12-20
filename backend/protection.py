"""Phase 2 authorization, append-only audit events, and shared request limits."""
from datetime import datetime
import os
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import StrictBool

import accounts

Role = Literal["victim", "helper", "admin", "bank_demo", "cybercrime_demo", "rbi_demo"]
LIMITS = {"login": 5, "register": 5, "case_create": 30, "upload": 30, "download": 60, "admin": 40, "suggest": 30, "practice": 40}
WINDOW_SECONDS = int(os.getenv("PHASE2_LIMIT_WINDOW_SECONDS", "60"))
if WINDOW_SECONDS < 1:
    raise ValueError("PHASE2_LIMIT_WINDOW_SECONDS must be positive.")
LIMITS = {name: int(os.getenv(f"PHASE2_LIMIT_{name.upper()}", default)) for name, default in LIMITS.items()}
if any(limit < 1 for limit in LIMITS.values()):
    raise ValueError("Phase 2 request limits must be positive.")

EVIDENCE_PATH = re.compile(r"^/api/cases/[^/]+/(?:evidence(?:/[^/]+(?:/ocr)?)?|evidence-index\.pdf)$")


class RoleUpdate(accounts.InputModel):
    role: Role


class Assignment(accounts.InputModel):
    helper_id: UUID | None
    evidence_access: StrictBool = False


def prepare_protection(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.helper_assignments (
            case_id uuid PRIMARY KEY REFERENCES fintrace_phase2.cases(id) ON DELETE CASCADE,
            helper_id uuid NOT NULL REFERENCES fintrace_phase2.accounts(id) ON DELETE CASCADE,
            evidence_access boolean NOT NULL DEFAULT false
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS phase2_helper_idx ON fintrace_phase2.helper_assignments(helper_id)")
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.audit_events (
            id uuid PRIMARY KEY,
            actor_id uuid,
            actor_role text NOT NULL,
            action text NOT NULL,
            resource_type text NOT NULL,
            resource_id uuid,
            result text NOT NULL CHECK (result IN ('success', 'failure')),
            happened_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS phase2_audit_date_idx ON fintrace_phase2.audit_events(happened_at DESC)")
    db.execute("""
        CREATE OR REPLACE FUNCTION fintrace_phase2.reject_audit_change() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Audit events are append-only'; END; $$
    """)
    db.execute("""
        CREATE OR REPLACE TRIGGER phase2_audit_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON fintrace_phase2.audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION fintrace_phase2.reject_audit_change()
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.rate_limits (
            bucket text NOT NULL, subject text NOT NULL, period bigint NOT NULL,
            hits integer NOT NULL, PRIMARY KEY (bucket, subject, period)
        )
    """)


def require_role(db, authorization, *roles):
    actor = accounts.require_account(db, authorization)
    if actor["role"] not in roles:
        raise HTTPException(403, "Your role does not permit this action.")
    return actor


def record(db, actor, action, resource_type, resource_id=None, result="success"):
    db.execute("""
        INSERT INTO fintrace_phase2.audit_events
            (id, actor_id, actor_role, action, resource_type, resource_id, result)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (uuid4(), actor["id"] if actor else None, actor["role"] if actor else "anonymous",
          action, resource_type, resource_id, result))


def rate_bucket(method, path):
    if path.startswith("/api/admin/"):
        return "admin"
    if path == "/api/authority-practice" or path.startswith("/api/authority-practice/"):
        return "practice"
    if method == "POST":
        if path == "/api/auth/login":
            return "login"
        if path == "/api/auth/register":
            return "register"
        if path == "/api/cases":
            return "case_create"
        if path == "/api/fraud-type/suggest":
            return "suggest"
    if EVIDENCE_PATH.fullmatch(path):
        if method == "POST":
            return "upload"
        if method == "GET":
            return "download"
    return None


def count_request(db, bucket, authorization, peer):
    actor = accounts.account_for_session(db, authorization) if bucket not in {"login", "register"} else None
    identity = f"account:{actor['id']}" if actor else f"ip:{peer}"
    now = db.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint AS epoch").fetchone()["epoch"]
    period = now // WINDOW_SECONDS
    db.execute("DELETE FROM fintrace_phase2.rate_limits WHERE period < %s", (period - 1,))
    hit = db.execute("""
        INSERT INTO fintrace_phase2.rate_limits (bucket, subject, period, hits)
        VALUES (%s, %s, %s, 1)
        ON CONFLICT (bucket, subject, period) DO UPDATE
        SET hits = least(fintrace_phase2.rate_limits.hits + 1, %s) RETURNING hits
    """, (bucket, identity, period, LIMITS[bucket] + 1)).fetchone()["hits"]
    return WINDOW_SECONDS - now % WINDOW_SECONDS if hit > LIMITS[bucket] else None


def list_audit(db, limit, offset, action, user_id, start: datetime | None, end: datetime | None):
    return db.execute("""
        SELECT id, actor_id, actor_role, action, resource_type, resource_id, result, happened_at
        FROM fintrace_phase2.audit_events
        WHERE (%s::text IS NULL OR action = %s)
          AND (%s::uuid IS NULL OR actor_id = %s)
          AND (%s::timestamptz IS NULL OR happened_at >= %s)
          AND (%s::timestamptz IS NULL OR happened_at < %s)
        ORDER BY happened_at DESC, id DESC LIMIT %s OFFSET %s
    """, (action, action, user_id, user_id, start, start, end, end, limit, offset)).fetchall()
