"""Local complaint records and isolated fictional authority exercises."""

from datetime import date, datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import StringConstraints

import accounts
import tracking

Channel = Literal["bank", "cybercrime", "rbi"]
Outcome = Literal["more_information", "unresolved", "resolved"]
REPLY_LABELS = {"more_information": "More information requested", "unresolved": "Still unresolved", "resolved": "Resolved"}


class Submission(accounts.InputModel):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    received_on: date


class Reply(accounts.InputModel):
    outcome: Outcome
    received_on: date


class PracticeReply(accounts.InputModel):
    outcome: Outcome


def prepare_complaints(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.complaint_channels (
            case_id uuid NOT NULL REFERENCES fintrace_phase2.cases(id) ON DELETE CASCADE,
            channel text NOT NULL CHECK (channel IN ('bank', 'cybercrime', 'rbi')),
            reference text NOT NULL,
            received_on date NOT NULL,
            outcome text CHECK (outcome IN ('more_information', 'unresolved', 'resolved')),
            replied_on date,
            PRIMARY KEY (case_id, channel)
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.authority_practice (
            id uuid PRIMARY KEY,
            owner_id uuid NOT NULL REFERENCES fintrace_phase2.accounts(id) ON DELETE CASCADE,
            channel text NOT NULL CHECK (channel IN ('bank', 'cybercrime', 'rbi')),
            created_at timestamptz NOT NULL DEFAULT now(),
            outcome text CHECK (outcome IN ('more_information', 'unresolved', 'resolved')),
            replied_at timestamptz,
            UNIQUE (owner_id, channel)
        )
    """)


def channels(db, case_id):
    return db.execute("""
        SELECT channel, reference, received_on, outcome, replied_on
        FROM fintrace_phase2.complaint_channels WHERE case_id = %s ORDER BY channel
    """, (case_id,)).fetchall()


def save_submission(db, case_id, channel, submission):
    if submission.received_on > datetime.now(timezone.utc).date():
        raise HTTPException(422, "Enter the date the organization received the complaint.")
    existing = db.execute("""
        SELECT reference, received_on, replied_on FROM fintrace_phase2.complaint_channels
        WHERE case_id = %s AND channel = %s FOR UPDATE
    """, (case_id, channel)).fetchone()
    if existing and existing["replied_on"] and submission.received_on > existing["replied_on"]:
        raise HTTPException(422, "The complaint date must be on or before the reply date.")
    if existing and existing["replied_on"] and submission.reference != existing["reference"]:
        raise HTTPException(422, "The reference is locked after a reply has been recorded.")
    return db.execute("""
        INSERT INTO fintrace_phase2.complaint_channels (case_id, channel, reference, received_on)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (case_id, channel) DO UPDATE
        SET reference = excluded.reference, received_on = excluded.received_on
        RETURNING channel, reference, received_on, outcome, replied_on
    """, (case_id, channel, submission.reference, submission.received_on)).fetchone()


def save_reply(db, case_id, channel, reply):
    record = db.execute("""
        SELECT reference, received_on, outcome, replied_on FROM fintrace_phase2.complaint_channels
        WHERE case_id = %s AND channel = %s FOR UPDATE
    """, (case_id, channel)).fetchone()
    if not record:
        raise HTTPException(422, "Record the complaint acknowledgement before adding a reply.")
    if not record["received_on"] <= reply.received_on <= datetime.now(timezone.utc).date():
        raise HTTPException(422, "Enter a reply date between the complaint date and today.")
    if record["replied_on"] and reply.received_on < record["replied_on"]:
        raise HTTPException(422, "The new reply cannot predate the last recorded reply.")
    updated = db.execute("""
        UPDATE fintrace_phase2.complaint_channels SET outcome = %s, replied_on = %s
        WHERE case_id = %s AND channel = %s
        RETURNING channel, reference, received_on, outcome, replied_on
    """, (reply.outcome, reply.received_on, case_id, channel)).fetchone()
    source = {"bank": "bank", "cybercrime": "police"}.get(channel)
    if source and (record["outcome"], record["replied_on"]) != (reply.outcome, reply.received_on):
        tracking.add_activity(db, case_id, source, reply.received_on, REPLY_LABELS[reply.outcome], record["reference"])
    return updated


def practice_rows(db, actor):
    channel = accounts.AUTHORITY_CHANNELS.get(actor["role"])
    fields = "id, channel, created_at, outcome, replied_at"
    if channel:
        return db.execute(f"""
            SELECT {fields} FROM fintrace_phase2.authority_practice
            WHERE channel = %s ORDER BY created_at DESC LIMIT 100
        """, (channel,)).fetchall()
    return db.execute(f"""
        SELECT {fields} FROM fintrace_phase2.authority_practice
        WHERE owner_id = %s ORDER BY created_at DESC
    """, (actor["id"],)).fetchall()


def start_practice(db, actor, channel):
    return db.execute("""
        INSERT INTO fintrace_phase2.authority_practice (id, owner_id, channel)
        VALUES (%s, %s, %s)
        ON CONFLICT (owner_id, channel) DO UPDATE SET channel = excluded.channel
        RETURNING id, channel, created_at, outcome, replied_at
    """, (uuid4(), actor["id"], channel)).fetchone()


def reply_to_practice(db, actor, practice_id, reply):
    record = db.execute("""
        UPDATE fintrace_phase2.authority_practice SET outcome = %s, replied_at = now()
        WHERE id = %s AND channel = %s
        RETURNING id, channel, created_at, outcome, replied_at
    """, (reply.outcome, practice_id, accounts.AUTHORITY_CHANNELS[actor["role"]])).fetchone()
    if not record:
        raise HTTPException(404, "This practice request is unavailable.")
    return record
