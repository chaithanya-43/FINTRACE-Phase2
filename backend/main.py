import hashlib
import os
import re
import secrets
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID, uuid4

import psycopg
from cryptography.fernet import Fernet
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import AwareDatetime, Field, StrictBool, StringConstraints
from PIL import Image
import pypdfium2
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import accounts
import complaints
import protection
import tracking
from evidence_ocr import PDF_RENDER_LOCK, scan_evidence
from evidence_pdf import evidence_index
from fraud_type import suggest_type
from guidance import amount_line, build_draft, plan

DATABASE_URL = os.environ["PHASE2_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
VAULT = Fernet(os.environ["PHASE2_EVIDENCE_KEY"].encode())
MAX_UPLOAD = 5 * 1024 * 1024
MAX_DEDUCTIONS = 20
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
SECRET_INPUT = re.compile(
    r"\b(?:otp|(?:upi\s+)?pin|cvv|(?:banking\s+)?password)\s*(?:(?:is|was)\s+)?"
    r"[:=]?\s*(?:\d{3,}|[\w!@#%^&*.-]{4,}(?=\s*$))",
    re.I,
)
FILE_SIGNATURES = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)
DraftText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
IncidentDescription = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1500)]


def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=5)


@asynccontextmanager
async def lifespan(_app):
    with connect() as db:
        db.execute("CREATE SCHEMA IF NOT EXISTS fintrace_phase2")
        db.execute("""
            CREATE TABLE IF NOT EXISTS fintrace_phase2.cases (
                id uuid PRIMARY KEY,
                access_hash text NOT NULL,
                incident jsonb NOT NULL,
                draft text NOT NULL,
                completed_steps text[] NOT NULL DEFAULT '{}',
                created_at timestamptz NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS fintrace_phase2.evidence (
                id uuid PRIMARY KEY,
                case_id uuid NOT NULL REFERENCES fintrace_phase2.cases(id),
                name text NOT NULL,
                media_type text NOT NULL,
                sha256 text NOT NULL,
                uploaded_at timestamptz NOT NULL DEFAULT now(),
                encrypted_bytes bytea NOT NULL
            )
        """)
        db.execute("ALTER TABLE fintrace_phase2.evidence ADD COLUMN IF NOT EXISTS ocr jsonb")
        accounts.prepare_accounts(db)
        tracking.prepare_tracking(db)
        protection.prepare_protection(db)
        complaints.prepare_complaints(db)
    yield


app = FastAPI(title="FINTRACE Phase 2", lifespan=lifespan)
log = logging.getLogger(__name__)


def request_limit(bucket, authorization, host):
    with connect() as db:
        return protection.count_request(db, bucket, authorization, host)


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    try:
        bucket = protection.rate_bucket(request.method, request.url.path)
        if bucket:
            delay = await run_in_threadpool(
                request_limit, bucket, request.headers.get("authorization"),
                request.client.host if request.client else "unknown",
            )
            if delay is not None:
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again later."},
                                    headers={"Retry-After": str(delay)})
        if bucket == "upload" and request.url.path.endswith("/evidence"):
            length = request.headers.get("content-length")
            if length is not None and (not length.isdecimal() or len(length) > 12 or int(length) > MAX_UPLOAD + 65_536):
                return JSONResponse(status_code=413, content={"detail": "Choose a file that is 5 MB or smaller."})
        response = await call_next(request)
    except Exception as error:
        log.error("FINTRACE request failed (%s)", type(error).__name__)
        return JSONResponse(status_code=500, content={"detail": "FINTRACE couldn’t complete the request."},
                            headers={"Cache-Control": "no-store"})
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def audit_denial(authorization, path, params):
    with connect() as db:
        actor = accounts.account_for_session(db, authorization)
        action = "login_failed" if path == "/api/auth/login" else "access_denied"
        target = params.get("file_id") or params.get("case_id") or params.get("user_id")
        try:
            resource_id = UUID(str(target)) if target else None
        except ValueError:
            resource_id = None
        resource = "evidence" if params.get("file_id") else "case" if params.get("case_id") else "account" if params.get("user_id") else "api"
        protection.record(db, actor, action, resource, resource_id, "failure")


@app.exception_handler(HTTPException)
async def safe_http_error(request: Request, error: HTTPException):
    if error.status_code in {401, 403} or (error.status_code == 404 and request.path_params):
        await run_in_threadpool(audit_denial, request.headers.get("authorization"), request.url.path,
                                request.path_params)
    return await http_exception_handler(request, error)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, error: RequestValidationError):
    return JSONResponse(status_code=422, content={
        "detail": [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()],
    })


class FraudTypeDescription(accounts.InputModel):
    description: IncidentDescription


class Deduction(accounts.InputModel):
    amount: Decimal = Field(gt=0, le=100000000, decimal_places=2)
    transaction_date: date
    utr: str = Field(default="", max_length=32, pattern=r"^[A-Za-z0-9-]*$")


class Incident(FraudTypeDescription):
    fraud_type: Literal["upi", "card", "loan_app", "investment"] = "upi"
    outcome: Literal["approved", "unrecognized", "no_loss"]
    amount: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=2)
    utr: str = Field(default="", max_length=32, pattern=r"^[A-Za-z0-9-]*$")
    transaction_date: date | None = None
    additional_deductions: list[Deduction] = Field(default_factory=list, max_length=MAX_DEDUCTIONS)


class DraftUpdate(accounts.InputModel):
    text: DraftText


TransactionText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
TransactionId = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64, pattern=r"^[A-Za-z0-9-]*$")]


class TransactionDetails(accounts.InputModel):
    upi_transaction_id: TransactionId = ""
    app_transaction_id: TransactionId = ""
    document_id: TransactionId = ""
    recipient: TransactionText = ""
    sender: TransactionText = ""
    bank: TransactionText = ""
    transaction_date: date | None = None
    transaction_time: time | None = None
    payment_status: TransactionText = ""
    payment_application: TransactionText = ""


class ReferenceUpdate(accounts.InputModel):
    utr: str = Field(max_length=32, pattern=r"^[A-Za-z0-9-]*$")
    amount: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=2)
    transaction: TransactionDetails | None = None


class StepUpdate(accounts.InputModel):
    completed: StrictBool


Access = Annotated[str | None, Header()]


def reject_secrets(value):
    if SECRET_INPUT.search(value):
        raise HTTPException(422, "Remove any OTPs, PINs, CVVs, or passwords before saving.")


def add_deduction(incident, deduction, deduction_id):
    existing = incident.setdefault("additional_deductions", [])
    entry = {**deduction.model_dump(mode="json"), "id": str(deduction_id)}
    for saved in existing:
        if saved["id"] == entry["id"]:
            if saved != entry:
                raise HTTPException(409, "This deduction has already been saved with different details.")
            return False
    if deduction.transaction_date > datetime.now(INDIA_TIME).date():
        raise HTTPException(422, "Enter the date the transaction occurred.")
    references = [incident["utr"], *(saved["utr"] for saved in existing)]
    if deduction.utr and deduction.utr.casefold() in {reference.casefold() for reference in references}:
        raise HTTPException(409, "That transaction reference is already on this case.")
    if len(existing) >= MAX_DEDUCTIONS:
        raise HTTPException(422, "This case already has 20 additional deductions.")
    existing.append(entry)
    return True


def get_case(db, case_id, authorization, *, lock=False, helper=False, evidence=False):
    token_hash = accounts.bearer_hash(authorization)
    if not token_hash:
        raise HTTPException(401, "Sign in or reopen a case saved in this browser.")
    actor = accounts.account_for_session(db, authorization)
    if actor and actor["role"] not in ({"victim", "helper"} if helper else {"victim"}):
        raise HTTPException(403, "Your role does not permit this action.")
    query = "SELECT * FROM fintrace_phase2.cases WHERE id = %s"
    case = db.execute(
        query + " FOR UPDATE" if lock else query,
        (case_id,),
    ).fetchone()
    if case and actor and actor["role"] == "helper":
        assigned = db.execute("""
            SELECT evidence_access FROM fintrace_phase2.helper_assignments
            WHERE case_id = %s AND helper_id = %s
        """, (case_id, actor["id"])).fetchone()
        if assigned:
            if evidence and not assigned["evidence_access"]:
                raise HTTPException(403, "Evidence access has not been granted for this case.")
            return {**case, "can_view_evidence": assigned["evidence_access"]}
    elif case and actor and case["owner_id"] == actor["id"]:
        return case
    elif case and not actor and case["owner_id"] is None and secrets.compare_digest(case["access_hash"], token_hash):
        return case
    if not actor:
        raise HTTPException(401, "Sign in or reopen a case saved in this browser.")
    raise HTTPException(404, "This case is unavailable.")


def list_evidence(db, case_id):
    return db.execute(
        """SELECT id, name, media_type, sha256, uploaded_at, ocr FROM fintrace_phase2.evidence
           WHERE case_id = %s ORDER BY uploaded_at, id""", (case_id,),
    ).fetchall()


def serialize_case(db, case):
    incident = {"fraud_type": "upi", "additional_deductions": [], **case["incident"]}
    return {
        "id": case["id"], "incident": incident, "draft": case["draft"],
        "draft_is_generated": case["draft"] == build_draft(incident),
        "created_at": case["created_at"], "steps": plan(incident, case["created_at"]),
        "completed_steps": case["completed_steps"],
        "can_view_evidence": case.get("can_view_evidence", True),
        "evidence": list_evidence(db, case["id"]) if case.get("can_view_evidence", True) else [],
        "status": case["status"], "payee": case["payee"], "app_name": case["app_name"],
    }


@app.get("/api/health")
def health():
    with connect() as db:
        db.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/api/fraud-type/suggest")
def suggest_fraud_type(payload: FraudTypeDescription, authorization: Access = None):
    if authorization:
        with connect() as db:
            protection.require_role(db, authorization, "victim")
    reject_secrets(payload.description)
    try:
        return suggest_type(payload.description)
    except (OSError, ValueError):
        raise HTTPException(503, "Suggestions are unavailable. Choose a fraud type to continue.") from None


@app.post("/api/cases", status_code=201)
def create_case(incident: Incident, authorization: Access = None):
    reject_secrets(incident.description)
    if incident.transaction_date and incident.transaction_date > datetime.now(timezone.utc).date():
        raise HTTPException(422, "Enter the date the transaction occurred.")
    if incident.outcome == "no_loss" and incident.amount is not None:
        raise HTTPException(422, "Leave the amount blank for an incident with no reported loss.")
    details = incident.model_dump(mode="json", exclude={"additional_deductions"})
    for deduction in incident.additional_deductions:
        add_deduction(details, deduction, uuid4())
    token = secrets.token_urlsafe(32)
    with connect() as db:
        actor = protection.require_role(db, authorization, "victim") if authorization else None
        owner = actor["id"] if actor else None
        case = db.execute(
            """INSERT INTO fintrace_phase2.cases (id, access_hash, incident, draft, created_at, owner_id)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
            (uuid4(), accounts.fingerprint(token), Jsonb(details), build_draft(details), datetime.now(timezone.utc), owner),
        ).fetchone()
        result = serialize_case(db, case)
        protection.record(db, actor, "case_created", "case", case["id"])
        if owner is None:
            result["access_token"] = token
        return result


@app.post("/api/auth/register", status_code=201)
def register(registration: accounts.Registration):
    with connect() as db:
        return accounts.register(db, registration)


@app.post("/api/auth/login")
def login(credentials: accounts.Login):
    with connect() as db:
        session = accounts.login(db, credentials)
        protection.record(db, session["account"], "login_succeeded", "account", session["account"]["id"])
        return session


@app.get("/api/auth/me")
def current_account(authorization: Access = None):
    with connect() as db:
        return accounts.require_account(db, authorization)


@app.get("/api/admin/users")
def admin_users(authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "admin")
        rows = db.execute("SELECT id, email, name, role FROM fintrace_phase2.accounts ORDER BY email").fetchall()
        protection.record(db, actor, "admin_users_viewed", "account")
        return rows


@app.patch("/api/admin/users/{user_id}/role")
def admin_update_role(user_id: UUID, update: protection.RoleUpdate, authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "admin")
        db.execute("LOCK TABLE fintrace_phase2.accounts IN SHARE ROW EXCLUSIVE MODE")
        actor = protection.require_role(db, authorization, "admin")
        if actor["id"] == user_id:
            raise HTTPException(403, "Another administrator must update your role.")
        user = db.execute("SELECT role, email FROM fintrace_phase2.accounts WHERE id = %s FOR UPDATE", (user_id,)).fetchone()
        if not user:
            raise HTTPException(404, "Account not found.")
        if update.role in accounts.AUTHORITY_CHANNELS and not user["email"].endswith("@fintrace.example.com"):
            raise HTTPException(422, "Use a fictional FINTRACE demo account for an authority role.")
        changed = db.execute("""
            UPDATE fintrace_phase2.accounts SET role = %s WHERE id = %s RETURNING id, email, name, role
        """, (update.role, user_id)).fetchone()
        if user["role"] == "helper" and update.role != "helper":
            db.execute("DELETE FROM fintrace_phase2.helper_assignments WHERE helper_id = %s", (user_id,))
        protection.record(db, actor, "user_role_changed", "account", user_id)
        return changed


@app.get("/api/admin/cases")
def admin_cases(authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "admin")
        rows = db.execute("""
            SELECT cases.id, cases.owner_id, cases.status, assignment.helper_id,
                coalesce(assignment.evidence_access, false) AS evidence_access
            FROM fintrace_phase2.cases AS cases
            LEFT JOIN fintrace_phase2.helper_assignments AS assignment ON assignment.case_id = cases.id
            WHERE cases.owner_id IS NOT NULL
            ORDER BY cases.created_at DESC
        """).fetchall()
        protection.record(db, actor, "admin_cases_viewed", "case")
        return rows


@app.put("/api/admin/cases/{case_id}/helper")
def assign_helper(case_id: UUID, assignment: protection.Assignment, authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "admin")
        if not db.execute("SELECT id FROM fintrace_phase2.cases WHERE id = %s AND owner_id IS NOT NULL", (case_id,)).fetchone():
            raise HTTPException(404, "Account-owned case not found.")
        if assignment.helper_id:
            helper = db.execute(
                "SELECT role FROM fintrace_phase2.accounts WHERE id = %s FOR SHARE", (assignment.helper_id,),
            ).fetchone()
            if not helper or helper["role"] != "helper":
                raise HTTPException(422, "Select an account with the helper role.")
            db.execute("""
                INSERT INTO fintrace_phase2.helper_assignments (case_id, helper_id, evidence_access)
                VALUES (%s, %s, %s) ON CONFLICT (case_id) DO UPDATE
                SET helper_id = excluded.helper_id, evidence_access = excluded.evidence_access
            """, (case_id, assignment.helper_id, assignment.evidence_access))
        else:
            db.execute("DELETE FROM fintrace_phase2.helper_assignments WHERE case_id = %s", (case_id,))
        protection.record(db, actor, "helper_assigned" if assignment.helper_id else "helper_unassigned", "case", case_id)
        return {"case_id": case_id, "helper_id": assignment.helper_id, "evidence_access": bool(assignment.helper_id and assignment.evidence_access)}


@app.get("/api/admin/audit")
def admin_audit(
    authorization: Access = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    action: Annotated[str | None, Query(pattern=r"^[a-z_]{1,60}$")] = None,
    user_id: UUID | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
):
    with connect() as db:
        actor = protection.require_role(db, authorization, "admin")
        if start and end and start >= end:
            raise HTTPException(422, "Choose an end after the start.")
        events = protection.list_audit(db, limit + 1, offset, action, user_id, start, end)
        protection.record(db, actor, "admin_audit_viewed", "audit")
        return {"events": events[:limit], "has_more": len(events) > limit}


@app.post("/api/auth/logout", status_code=204)
def logout(authorization: Access = None):
    with connect() as db:
        db.execute("DELETE FROM fintrace_phase2.sessions WHERE token_hash = %s", (accounts.bearer_hash(authorization),))
    return Response(status_code=204)


@app.get("/api/cases")
def list_cases(authorization: Access = None):
    with connect() as db:
        account = protection.require_role(db, authorization, "victim", "helper")
        if account["role"] == "helper":
            return db.execute(
                f"""SELECT {tracking.SUMMARY_FIELDS} FROM fintrace_phase2.cases AS cases
                    JOIN fintrace_phase2.helper_assignments AS assignment ON assignment.case_id = cases.id
                    WHERE assignment.helper_id = %s ORDER BY cases.created_at DESC""", (account["id"],),
            ).fetchall()
        return db.execute(
            f"""SELECT {tracking.SUMMARY_FIELDS}
                FROM fintrace_phase2.cases AS cases WHERE owner_id = %s ORDER BY created_at DESC""",
            (account["id"],),
        ).fetchall()


@app.post("/api/cases/browser")
def list_browser_cases(payload: accounts.ClaimCases):
    with connect() as db:
        return db.execute(
            f"""SELECT {tracking.SUMMARY_FIELDS}
                FROM fintrace_phase2.cases AS cases
                WHERE owner_id IS NULL AND EXISTS (
                    SELECT 1 FROM unnest(%s::uuid[], %s::text[]) AS saved(id, access_hash)
                    WHERE saved.id = cases.id AND saved.access_hash = cases.access_hash
                ) ORDER BY created_at DESC""",
            ([item.id for item in payload.cases], [accounts.fingerprint(item.token) for item in payload.cases]),
        ).fetchall()


@app.post("/api/auth/claim-cases")
def claim_cases(payload: accounts.ClaimCases, authorization: Access = None):
    with connect() as db:
        account = protection.require_role(db, authorization, "victim")
        claimed = []
        for case in sorted(payload.cases, key=lambda item: item.id):
            record = db.execute(
                """UPDATE fintrace_phase2.cases SET owner_id = %s
                   WHERE id = %s AND access_hash = %s AND (owner_id IS NULL OR owner_id = %s)
                   RETURNING id""",
                (account["id"], case.id, accounts.fingerprint(case.token), account["id"]),
            ).fetchone()
            if record:
                claimed.append(record["id"])
        return {"claimed": claimed}


@app.get("/api/cases/{case_id}")
def read_case(case_id: UUID, authorization: Access = None):
    with connect() as db:
        return serialize_case(db, get_case(db, case_id, authorization, helper=True))


@app.get("/api/cases/{case_id}/activity")
def case_activity(case_id: UUID, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization, helper=True)
        return tracking.list_activity(db, case_id)


@app.get("/api/cases/{case_id}/complaints")
def complaint_channels(case_id: UUID, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization)
        return complaints.channels(db, case_id)


@app.put("/api/cases/{case_id}/complaints/{channel}/submission")
def record_complaint_submission(case_id: UUID, channel: complaints.Channel, payload: complaints.Submission,
                                authorization: Access = None):
    reject_secrets(payload.reference)
    with connect() as db:
        get_case(db, case_id, authorization, lock=True)
        result = complaints.save_submission(db, case_id, channel, payload)
        protection.record(db, accounts.account_for_session(db, authorization), "complaint_submission_recorded", "case", case_id)
        return result


@app.put("/api/cases/{case_id}/complaints/{channel}/reply")
def record_complaint_reply(case_id: UUID, channel: complaints.Channel, payload: complaints.Reply,
                           authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization, lock=True)
        result = complaints.save_reply(db, case_id, channel, payload)
        protection.record(db, accounts.account_for_session(db, authorization), "complaint_reply_recorded", "case", case_id)
        return result


@app.get("/api/authority-practice")
def authority_practice_queue(authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "victim", *accounts.AUTHORITY_CHANNELS)
        return complaints.practice_rows(db, actor)


@app.post("/api/authority-practice/{channel}", status_code=201)
def create_authority_practice(channel: complaints.Channel, authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, "victim")
        exercise = complaints.start_practice(db, actor, channel)
        return exercise


@app.put("/api/authority-practice/{practice_id}/reply")
def send_practice_reply(practice_id: UUID, payload: complaints.PracticeReply, authorization: Access = None):
    with connect() as db:
        actor = protection.require_role(db, authorization, *accounts.AUTHORITY_CHANNELS)
        result = complaints.reply_to_practice(db, actor, practice_id, payload)
        protection.record(db, actor, "practice_reply_recorded", "authority_practice", practice_id)
        return result


@app.post("/api/cases/{case_id}/helper-notes", status_code=201)
def add_helper_note(case_id: UUID, note: tracking.HelperNote, authorization: Access = None):
    reject_secrets(note.text)
    with connect() as db:
        actor = protection.require_role(db, authorization, "helper")
        get_case(db, case_id, authorization, helper=True)
        tracking.add_activity(db, case_id, "helper_note", datetime.now(timezone.utc).date(), note.text)
        protection.record(db, actor, "helper_note_added", "case", case_id)
        return tracking.list_activity(db, case_id)


@app.patch("/api/cases/{case_id}/tracking")
def update_case_tracking(case_id: UUID, update: tracking.CaseTrackingUpdate, authorization: Access = None):
    for value in (update.payee, update.app_name):
        if value:
            reject_secrets(value)
    with connect() as db:
        case = get_case(db, case_id, authorization, lock=True)
        updated = tracking.update_tracking(db, case, update, datetime.now(timezone.utc).date())
        if updated["status"] != case["status"]:
            actor = accounts.account_for_session(db, authorization)
            protection.record(db, actor, "case_status_changed", "case", case_id)
            if updated["status"] == "closed":
                protection.record(db, actor, "case_closed", "case", case_id)
        return serialize_case(db, updated)


@app.post("/api/cases/{case_id}/follow-ups", status_code=201)
def add_follow_up(case_id: UUID, follow_up: tracking.FollowUp, authorization: Access = None):
    reject_secrets(follow_up.text)
    with connect() as db:
        get_case(db, case_id, authorization, helper=True)
        tracking.add_activity(db, case_id, "follow_up", follow_up.due_on, follow_up.text)
        return tracking.list_activity(db, case_id)


@app.patch("/api/cases/{case_id}/follow-ups/{activity_id}")
def complete_follow_up(case_id: UUID, activity_id: UUID, update: StepUpdate, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization, helper=True)
        changed = db.execute("""
            UPDATE fintrace_phase2.case_activity SET completed_at =
                CASE WHEN %s THEN coalesce(completed_at, now()) ELSE NULL END
            WHERE case_id = %s AND id = %s AND kind = 'follow_up' RETURNING id
        """, (update.completed, case_id, activity_id)).fetchone()
        if not changed:
            raise HTTPException(404, "Follow-up not found.")
        return tracking.list_activity(db, case_id)


@app.post("/api/cases/{case_id}/replies", status_code=201)
def log_reply(case_id: UUID, reply: tracking.Reply, authorization: Access = None):
    reject_secrets(reply.text)
    reject_secrets(reply.reference)
    if reply.received_on > datetime.now(timezone.utc).date():
        raise HTTPException(422, "Enter the date you received the response.")
    with connect() as db:
        get_case(db, case_id, authorization)
        tracking.add_activity(db, case_id, reply.source, reply.received_on, reply.text, reply.reference)
        return tracking.list_activity(db, case_id)


@app.patch("/api/cases/{case_id}/reference")
def save_reference(case_id: UUID, update: ReferenceUpdate, authorization: Access = None):
    if update.transaction:
        if update.transaction.transaction_date and update.transaction.transaction_date > datetime.now(timezone.utc).date():
            raise HTTPException(422, "Enter the date the transaction occurred.")
        for value in update.transaction.model_dump().values():
            if isinstance(value, str):
                reject_secrets(value)
    with connect() as db:
        case = get_case(db, case_id, authorization, lock=True)
        incident = {**case["incident"], "utr": update.utr}
        if update.utr and any(update.utr.casefold() == item["utr"].casefold() for item in incident.get("additional_deductions", [])):
            raise HTTPException(409, "That transaction reference is already on this case.")
        if update.transaction:
            incident["transaction"] = update.transaction.model_dump(mode="json")
        if "amount" in update.model_fields_set:
            if incident["outcome"] == "no_loss" and update.amount is not None:
                raise HTTPException(422, "Leave the amount blank for an incident with no reported loss.")
            incident["amount"] = str(update.amount) if update.amount is not None else None
        previous = f"Transaction reference (UTR): {case['incident']['utr'] or 'Not provided'}"
        replacement = f"Transaction reference (UTR): {update.utr or 'Not provided'}"
        draft = case["draft"].replace(previous, replacement, 1)
        draft = draft.replace(amount_line(case["incident"]["amount"]), amount_line(incident["amount"]), 1)
        changed = db.execute(
            "UPDATE fintrace_phase2.cases SET incident = %s, draft = %s WHERE id = %s RETURNING *",
            (Jsonb(incident), draft, case_id),
        ).fetchone()
        return serialize_case(db, changed)


@app.patch("/api/cases/{case_id}/draft")
def save_draft(case_id: UUID, update: DraftUpdate, authorization: Access = None):
    reject_secrets(update.text)
    with connect() as db:
        get_case(db, case_id, authorization)
        changed = db.execute(
            "UPDATE fintrace_phase2.cases SET draft = %s WHERE id = %s RETURNING *", (update.text, case_id),
        ).fetchone()
        return serialize_case(db, changed)


@app.put("/api/cases/{case_id}/deductions/{deduction_id}")
def record_deduction(case_id: UUID, deduction_id: UUID, deduction: Deduction, authorization: Access = None):
    with connect() as db:
        case = get_case(db, case_id, authorization, lock=True)
        incident = case["incident"]
        if not add_deduction(incident, deduction, deduction_id):
            return serialize_case(db, case)
        changed = db.execute(
            "UPDATE fintrace_phase2.cases SET incident = %s WHERE id = %s RETURNING *",
            (Jsonb(incident), case_id),
        ).fetchone()
        protection.record(db, accounts.account_for_session(db, authorization), "additional_deduction_recorded", "case", case_id)
        return serialize_case(db, changed)


@app.patch("/api/cases/{case_id}/steps/{step_id}")
def change_step(case_id: UUID, step_id: str, update: StepUpdate, authorization: Access = None):
    with connect() as db:
        case = get_case(db, case_id, authorization)
        if step_id not in {step["id"] for step in plan(case["incident"], case["created_at"])}:
            raise HTTPException(404, "This step is not part of the case.")
        changed = db.execute(
            """UPDATE fintrace_phase2.cases SET completed_steps =
                CASE WHEN %s THEN array_append(array_remove(completed_steps, %s), %s)
                     ELSE array_remove(completed_steps, %s) END
               WHERE id = %s RETURNING *""",
            (update.completed, step_id, step_id, step_id, case_id),
        ).fetchone()
        return serialize_case(db, changed)


@app.post("/api/cases/{case_id}/evidence", status_code=201)
def upload_evidence(case_id: UUID, file: Annotated[UploadFile, File()], authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization)
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Choose a file that is 5 MB or smaller.")
        media_type = next((kind for signature, kind in FILE_SIGNATURES if data.startswith(signature)), None)
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            media_type = "image/webp"
        if not media_type:
            raise HTTPException(415, "Choose a PNG, JPEG, WebP, or PDF file.")
        try:
            if media_type == "application/pdf":
                with PDF_RENDER_LOCK, pypdfium2.PdfDocument(data) as document:
                    if not len(document):
                        raise ValueError("Empty PDF")
            else:
                with Image.open(BytesIO(data)) as image:
                    if image.width * image.height > 20_000_000:
                        raise ValueError("Image too large")
                    image.verify()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, pypdfium2.PdfiumError):
            raise HTTPException(415, "This file is damaged or uses an unsupported format.") from None
        name = re.sub(r"[\x00-\x1f\x7f]", "", file.filename or "Evidence")[:150]
        if "/" in name or "\\" in name or name in {".", ".."}:
            raise HTTPException(422, "Use a filename without a folder path.")
        reject_secrets(name)
        file_id = uuid4()
        db.execute(
            """INSERT INTO fintrace_phase2.evidence (id, case_id, name, media_type, sha256, encrypted_bytes)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (file_id, case_id, name or "Evidence", media_type, hashlib.sha256(data).hexdigest(), VAULT.encrypt(data)),
        )
        protection.record(db, accounts.account_for_session(db, authorization), "evidence_uploaded", "evidence", file_id)
    return save_ocr_result(case_id, file_id, data, media_type, authorization)


def save_ocr_result(case_id, file_id, data, media_type, authorization, *, retry=False):
    result = scan_evidence(data, media_type)
    if retry and result["status"] != "complete":
        raise HTTPException(503, "The scan couldn’t finish. Try again in a moment.")
    with connect() as db:
        case = get_case(db, case_id, authorization)
        db.execute(
            "UPDATE fintrace_phase2.evidence SET ocr = %s WHERE case_id = %s AND id = %s",
            (Jsonb(result), case_id, file_id),
        )
        return serialize_case(db, case)


@app.get("/api/cases/{case_id}/evidence-index.pdf")
def download_index(case_id: UUID, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization, helper=True, evidence=True)
        files = list_evidence(db, case_id)
        pdf = evidence_index(case_id, files)
        protection.record(db, accounts.account_for_session(db, authorization), "evidence_index_downloaded", "case", case_id)
    return Response(
        pdf, media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="fintrace-evidence-{case_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/cases/{case_id}/evidence/{file_id}/ocr")
def retry_ocr(case_id: UUID, file_id: UUID, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization)
        item = db.execute(
            "SELECT encrypted_bytes, media_type FROM fintrace_phase2.evidence WHERE case_id = %s AND id = %s",
            (case_id, file_id),
        ).fetchone()
    if not item:
        raise HTTPException(404, "Evidence file not found.")
    return save_ocr_result(case_id, file_id, VAULT.decrypt(item["encrypted_bytes"]), item["media_type"],
                           authorization, retry=True)


@app.get("/api/cases/{case_id}/evidence/{file_id}")
def retrieve_evidence(case_id: UUID, file_id: UUID, authorization: Access = None):
    with connect() as db:
        get_case(db, case_id, authorization, helper=True, evidence=True)
        evidence = db.execute(
            "SELECT media_type, encrypted_bytes FROM fintrace_phase2.evidence WHERE id = %s AND case_id = %s",
            (file_id, case_id),
        ).fetchone()
        if not evidence:
            raise HTTPException(404, "Evidence file not found.")
        data = VAULT.decrypt(evidence["encrypted_bytes"])
        protection.record(db, accounts.account_for_session(db, authorization), "evidence_downloaded", "evidence", file_id)
        return Response(
            data, media_type=evidence["media_type"],
            headers={"Content-Disposition": "attachment", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
