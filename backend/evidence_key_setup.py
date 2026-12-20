"""Prepare the local evidence key without printing or rotating an existing key."""

import os
from contextlib import contextmanager
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet
import psycopg

ROOT = Path(__file__).resolve().parents[1]
KEY_LINE = re.compile(r"^PHASE2_EVIDENCE_KEY[ \t]*=[^\r\n]*", re.M)


def dotenv_key(contents):
    entries = KEY_LINE.findall(contents)
    if len(entries) > 1:
        raise ValueError("Keep only one PHASE2_EVIDENCE_KEY setting in .env.")
    return entries[0].split("=", 1)[1].strip().strip("\"'") if entries else ""


def evidence_exists(database_url):
    url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url, connect_timeout=5) as db:
        table_exists = db.execute("SELECT to_regclass('fintrace_phase2.evidence') IS NOT NULL").fetchone()[0]
        return table_exists and db.execute("SELECT EXISTS (SELECT 1 FROM fintrace_phase2.evidence)").fetchone()[0]


@contextmanager
def setup_lock(root):
    runtime = root / ".local"
    runtime.mkdir(exist_ok=True)
    with (runtime / "evidence-key-setup.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def prepare_key(root, configured="", database_url=""):
    with setup_lock(root):
        write_key_configuration(root, configured, database_url)


def write_key_configuration(root, configured, database_url):
    dotenv = root / ".env"
    legacy = root / ".local" / "evidence.key"
    contents = dotenv.read_text(encoding="utf-8-sig") if dotenv.is_file() else ""
    saved = dotenv_key(contents)
    old_key = legacy.read_text(encoding="utf-8-sig").strip() if legacy.is_file() else ""
    if old_key and any(key and key != old_key for key in (configured, saved)):
        raise ValueError("The legacy evidence key differs from the configured key. Resolve the mismatch before starting.")
    key = configured or saved or old_key
    if not key:
        if not database_url or evidence_exists(database_url):
            raise ValueError("Set the original PHASE2_EVIDENCE_KEY in .env before opening an existing evidence vault.")
        key = Fernet.generate_key().decode("ascii")
    try:
        Fernet(key.encode("ascii"))
    except (ValueError, UnicodeError):
        raise ValueError("PHASE2_EVIDENCE_KEY must contain a valid Fernet key.") from None

    if not saved and (old_key or not configured):
        line = f"PHASE2_EVIDENCE_KEY={key}"
        updated = KEY_LINE.sub(line, contents) if KEY_LINE.search(contents) else contents.rstrip("\n") + "\n" + line + "\n"
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, prefix=".env.", delete=False) as temp:
            temp.write(updated.lstrip("\n"))
            temp.flush()
            os.fsync(temp.fileno())
        staged = Path(temp.name)
        try:
            os.replace(staged, dotenv)
        finally:
            staged.unlink(missing_ok=True)

    if old_key:
        if dotenv_key(dotenv.read_text(encoding="utf-8-sig")) != old_key:
            raise ValueError("Could not verify the migrated key in .env. The earlier key file was preserved.")
        legacy.unlink()


if __name__ == "__main__":
    try:
        prepare_key(ROOT, os.getenv("PHASE2_EVIDENCE_KEY", ""), os.getenv("PHASE2_DATABASE_URL", ""))
    except (OSError, psycopg.Error):
        raise SystemExit("Could not prepare the evidence key. Check .env permissions and database availability.") from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
