"""Event-driven entry points for the isolated synthetic cloud pilot."""

import os
import socket
from pathlib import Path
from types import SimpleNamespace

from app.db import connect
from app.models import Job
from app.service import now, owned_jobs
from runtime import LIMIT, application, tick
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

WAKE = "/wake/outbox.sock"


def notify():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as signal:
        signal.setblocking(False)
        try:
            signal.sendto(b"1", WAKE)
        except OSError:
            # A full queue already has a wakeup. A restarting worker sweeps on boot.
            pass


def api():
    app = application()

    @app.middleware("http")
    async def wake_after_commit(request, call_next):
        response = await call_next(request)
        if request.method == "POST" and response.status_code < 300:
            notify()
        return response

    notify()
    return app


def worker():
    engine, sessions = connect(os.environ["DATABASE_URL"], business_id="fictional-shop")
    target = SimpleNamespace(
        business_id="fictional-shop",
        n8n_ingest_url=os.environ["PILOT_WEBHOOK"],
        n8n_signing_key=os.environ["N8N_SIGNING_KEY"],
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as signal:
        Path(WAKE).unlink(missing_ok=True)
        signal.bind(WAKE)
        failures = 0
        while True:
            try:
                tick(sessions, target)
                with sessions() as db:
                    due = db.scalar(
                        owned_jobs(db)
                        .where(Job.status == "pending", Job.dispatch_attempts < LIMIT)
                        .with_only_columns(
                            func.min(func.greatest(Job.due_at, Job.dispatch_after))
                        )
                    )
                failures = 0
                delay = None if due is None else max(1, due - now())
            except SQLAlchemyError:
                failures += 1
                delay = 2**failures if failures <= LIMIT else None
                print("Storage unavailable. Recovery scheduled:", delay is not None)
            finally:
                engine.dispose()
            signal.settimeout(delay)
            try:
                signal.recv(1)
            except TimeoutError:
                pass


if __name__ == "__main__":
    worker()
