"""Disposable PostgreSQL and real HTTP lifecycle for the Phase 2 checks."""

from contextlib import contextmanager
from pathlib import Path
import os
import socket
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import uvicorn

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def disposable_database(base):
    name = f"fintrace_nfr_{uuid4().hex}"
    with psycopg.connect(base, autocommit=True, connect_timeout=5) as controller:
        controller.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield make_conninfo(base, dbname=name)
        finally:
            controller.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def configure_isolated_app(url):
    os.environ["PHASE2_DATABASE_URL"] = url
    os.environ["PHASE2_EVIDENCE_KEY"] = Fernet.generate_key().decode("ascii")


def wait_for_http(url, *, deadline=15):
    expires = monotonic() + deadline
    with httpx.Client(trust_env=False, timeout=1) as client:
        while monotonic() < expires:
            try:
                if client.get(url).is_success:
                    return
            except httpx.RequestError:
                pass
            sleep(.15)
    raise RuntimeError(f"The isolated app did not become ready at {url}.")


@contextmanager
def serve_api(app):
    server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False, log_level="warning"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/api"
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            wait_for_http(url + "/health")
            yield url
        finally:
            server.should_exit = True
            worker.join(timeout=20)
            if worker.is_alive():
                raise RuntimeError("The isolated API did not shut down.")
