"""Local rehearsal only. The API never dispatches in the request process."""

import os
import time
from types import SimpleNamespace

from app.config import Settings
from app.db import connect
from app.dispatch import dispatch_pending
from app.main import create_app
from app.models import Alert, Job
from app.service import now, owned_jobs
from sqlalchemy import func, literal
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError

LIMIT = 6


def signed_app(settings, intake_key):
    return create_app(settings, intake_key=intake_key)


def application():
    settings = Settings(_env_file=None, n8n_ingest_url="")
    app = signed_app(settings, os.environ["INTAKE_KEY"])
    if os.environ.get("LR_PILOT") == "hubspot":
        from app.hubspot import HubSpot, read_key

        if settings.business_id != "fictional-shop":
            raise ValueError("Pilot business mismatch")
        provider = HubSpot(settings.business_id, read_key("/run/secrets/hubspot"))
        app.state.sessions.configure(
            info={"business": settings.business_id, "crm": provider}
        )
    return app


def tick(sessions, target):
    dispatch_pending(sessions, target, limit=LIMIT)
    with sessions.begin() as db:
        owned = owned_jobs(db)
        counts = {"failed": 0, "unknown": 0, "exhausted": 0}
        counts.update(
            db.execute(
                owned.with_only_columns(Job.status, func.count()).group_by(Job.status)
            ).all()
        )
        exhausted = (
            (Job.status == "pending")
            & (Job.dispatch_attempts >= LIMIT)
            & (Job.dispatch_after <= now())
        )
        counts["exhausted"] = db.scalar(
            owned.with_only_columns(func.count(), maintain_column_froms=True).where(
                exhausted
            )
        )
        insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
        for reason, condition in (
            ("failed", Job.status == "failed"),
            ("unknown", Job.status == "unknown"),
            ("exhausted", exhausted),
        ):
            if counts[reason]:
                rows = owned.with_only_columns(
                    Job.id, literal(reason), literal(now())
                ).where(condition)
                db.execute(
                    insert(Alert)
                    .from_select(["job_id", "reason", "occurred_at"], rows)
                    .on_conflict_do_nothing()
                )
        return counts


def run():
    engine, sessions = connect(
        os.environ["DATABASE_URL"], business_id=os.environ["BUSINESS_ID"]
    )
    # Cleartext is confined to the internal Compose bridge. Keep Settings HTTPS-only.
    target = SimpleNamespace(
        business_id=os.environ["BUSINESS_ID"],
        n8n_ingest_url="http://n8n:5678/webhook/leadrelay-ingest",
        n8n_signing_key=os.environ["N8N_SIGNING_KEY"],
    )
    previous = None
    try:
        while True:
            try:
                counts = tick(sessions, target)
            except SQLAlchemyError:
                counts = {"storage_unavailable": True}
            if counts != previous:
                print("outbox", counts, flush=True)
                previous = counts
            time.sleep(2)
    finally:
        engine.dispose()


if __name__ == "__main__":
    run()
