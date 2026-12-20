from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import StringConstraints
from accounts import InputModel

CaseStatus = Literal["open", "in_progress", "awaiting_response", "closed"]
PartyName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
ActivityText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
STATUS_LABELS = {
    "open": "Open",
    "in_progress": "In progress",
    "awaiting_response": "Awaiting response",
    "closed": "Closed",
}


class CaseTrackingUpdate(InputModel):
    status: CaseStatus | None = None
    payee: PartyName | None = None
    app_name: PartyName | None = None


class FollowUp(InputModel):
    due_on: date
    text: ActivityText


class Reply(InputModel):
    source: Literal["bank", "police"]
    received_on: date
    text: ActivityText
    reference: PartyName = ""


class HelperNote(InputModel):
    text: ActivityText


SUMMARY_FIELDS = """
    cases.id, cases.created_at, cases.status, cases.payee, cases.app_name,
    coalesce(cases.incident->>'fraud_type', 'upi') AS fraud_type,
    (SELECT min(happened_on) FROM fintrace_phase2.case_activity
        WHERE case_id = cases.id AND kind = 'follow_up' AND completed_at IS NULL) AS next_follow_up
"""


def prepare_tracking(db):
    db.execute("""
        ALTER TABLE fintrace_phase2.cases
            ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'in_progress', 'awaiting_response', 'closed')),
            ADD COLUMN IF NOT EXISTS payee text NOT NULL DEFAULT '',
            ADD COLUMN IF NOT EXISTS app_name text NOT NULL DEFAULT ''
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.case_activity (
            id uuid PRIMARY KEY,
            case_id uuid NOT NULL REFERENCES fintrace_phase2.cases(id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN ('status', 'follow_up', 'bank', 'police')),
            happened_on date NOT NULL,
            text text NOT NULL,
            reference text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS phase2_activity_case_idx
        ON fintrace_phase2.case_activity(case_id, happened_on DESC)
    """)
    db.execute("""
        ALTER TABLE fintrace_phase2.case_activity DROP CONSTRAINT IF EXISTS case_activity_kind_check,
        ADD CONSTRAINT case_activity_kind_check CHECK (kind IN ('status', 'follow_up', 'bank', 'police', 'helper_note'))
    """)


def add_activity(db, case_id, kind, happened_on, text, reference=""):
    db.execute("""
        INSERT INTO fintrace_phase2.case_activity (id, case_id, kind, happened_on, text, reference)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (uuid4(), case_id, kind, happened_on, text, reference))


def update_tracking(db, case, update, today):
    status = update.status if update.status is not None else case["status"]
    payee = update.payee if update.payee is not None else case["payee"]
    app_name = update.app_name if update.app_name is not None else case["app_name"]
    changed = db.execute("""
        UPDATE fintrace_phase2.cases SET status = %s, payee = %s, app_name = %s
        WHERE id = %s RETURNING *
    """, (status, payee, app_name, case["id"])).fetchone()
    if status != case["status"]:
        add_activity(db, case["id"], "status", today, f"Status changed to {STATUS_LABELS[status]}")
    return changed


def list_activity(db, case_id):
    return db.execute("""
        SELECT id, kind, happened_on, text, reference, completed_at
        FROM fintrace_phase2.case_activity WHERE case_id = %s
        ORDER BY happened_on DESC, created_at DESC, id
    """, (case_id,)).fetchall()
