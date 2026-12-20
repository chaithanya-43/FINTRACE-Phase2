"""Promote an existing account to the first admin using trusted database access."""
import argparse
import os

import psycopg

import protection


def bootstrap(url, email):
    with psycopg.connect(url, connect_timeout=5) as db:
        db.execute("LOCK TABLE fintrace_phase2.accounts IN SHARE ROW EXCLUSIVE MODE")
        if db.execute("SELECT 1 FROM fintrace_phase2.accounts WHERE role = 'admin' LIMIT 1").fetchone():
            raise SystemExit("An administrator already exists. Use the admin dashboard to manage roles.")
        row = db.execute(
            "UPDATE fintrace_phase2.accounts SET role = 'admin' WHERE email = %s RETURNING id",
            (email.strip().lower(),),
        ).fetchone()
        if not row:
            raise SystemExit("Register the account before provisioning the first administrator.")
        protection.record(db, None, "admin_bootstrapped", "account", row[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    args = parser.parse_args()
    url = os.environ["PHASE2_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    bootstrap(url, args.email)
    print("First administrator provisioned.")
