import hashlib
import secrets
from typing import Annotated
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
AUTHORITY_CHANNELS = {"bank_demo": "bank", "cybercrime_demo": "cybercrime", "rbi_demo": "rbi"}


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(InputModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    password: str = Field(min_length=10, max_length=128)


class GuestCase(InputModel):
    id: UUID
    token: str = Field(min_length=32, max_length=128)


class ClaimCases(InputModel):
    cases: list[GuestCase] = Field(max_length=100)


def prepare_accounts(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.accounts (
            id uuid PRIMARY KEY,
            name text NOT NULL,
            email text NOT NULL UNIQUE,
            password_hash text NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS fintrace_phase2.sessions (
            token_hash text PRIMARY KEY,
            account_id uuid NOT NULL REFERENCES fintrace_phase2.accounts(id) ON DELETE CASCADE,
            expires_at timestamptz NOT NULL DEFAULT now() + interval '8 hours'
        )
    """)
    db.execute("""
        ALTER TABLE fintrace_phase2.cases ADD COLUMN IF NOT EXISTS owner_id uuid
        REFERENCES fintrace_phase2.accounts(id)
    """)
    db.execute("CREATE INDEX IF NOT EXISTS phase2_cases_owner_idx ON fintrace_phase2.cases(owner_id, created_at DESC)")
    db.execute("""
        ALTER TABLE fintrace_phase2.accounts ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'victim'
    """)
    db.execute("""
        ALTER TABLE fintrace_phase2.accounts DROP CONSTRAINT IF EXISTS accounts_role_check,
        ADD CONSTRAINT accounts_role_check CHECK (role IN (
            'victim', 'helper', 'admin', 'bank_demo', 'cybercrime_demo', 'rbi_demo'
        ))
    """)


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def bearer_hash(authorization):
    if authorization and authorization.startswith("Bearer "):
        return fingerprint(authorization.removeprefix("Bearer "))
    return None


def account_for_session(db, authorization):
    return db.execute(
        """SELECT accounts.id, accounts.name, accounts.email, accounts.role
           FROM fintrace_phase2.sessions AS sessions
           JOIN fintrace_phase2.accounts AS accounts ON accounts.id = sessions.account_id
           WHERE sessions.token_hash = %s AND sessions.expires_at > now()""",
        (bearer_hash(authorization),),
    ).fetchone()


def require_account(db, authorization):
    account = account_for_session(db, authorization)
    if not account:
        raise HTTPException(401, "Sign in to continue.")
    return account


def new_session(db, account):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO fintrace_phase2.sessions (token_hash, account_id) VALUES (%s, %s)",
        (fingerprint(token), account["id"]),
    )
    return {"account": account, "access_token": token}


def register(db, registration):
    account = db.execute(
        """INSERT INTO fintrace_phase2.accounts (id, name, email, password_hash)
           VALUES (%s, %s, %s, %s) ON CONFLICT (email) DO NOTHING
           RETURNING id, name, email, role""",
        (uuid4(), registration.name, registration.email.lower(), PASSWORDS.hash(registration.password)),
    ).fetchone()
    if not account:
        raise HTTPException(409, "An account already uses this email. Sign in to continue.")
    return new_session(db, account)


def login(db, credentials):
    record = db.execute(
        "SELECT id, name, email, role, password_hash FROM fintrace_phase2.accounts WHERE email = %s",
        (credentials.email.lower(),),
    ).fetchone()
    try:
        PASSWORDS.verify(record["password_hash"] if record else DUMMY_HASH, credentials.password)
    except VerificationError:
        raise HTTPException(401, "That email and password don’t match.") from None
    if not record:
        raise HTTPException(401, "That email and password don’t match.")
    record.pop("password_hash")
    return new_session(db, record)
