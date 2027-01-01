"""Loopback-only WhatsApp rehearsal. No send route and no background dispatcher."""

import hmac
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import uvicorn
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import text, update

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
from app import service
from app.db import connect
from app.main import BodyLimit
from app.models import Attempt, InternalReceipt, Job
from app.schemas import DemoEvent
from app.security import digest
from app.whatsapp import BUSINESS, TEXT, Rejected, WhatsApp


@contextmanager
def transaction(sessions):
    with sessions.begin() as db:
        if db.bind.dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        if db.info["business"] != BUSINESS:
            raise ValueError("Wrong sandbox")
        yield db


def initial(db):
    return db.scalar(
        service.owned_jobs(db).where(Job.action == "initial").with_for_update(of=Job)
    )


def bind(db, adapter):
    identity = digest(f"{adapter.waba_id}/{adapter.phone_id}/{adapter.to}/{TEXT}")
    key = "sandbox-binding"
    old = db.get(InternalReceipt, (BUSINESS, key))
    if old and old.payload_hash != identity:
        raise ValueError("Sandbox identity changed")
    if not old:
        db.add(
            InternalReceipt(
                tenant=BUSINESS, event_id=key, payload_hash=identity, response={}
            )
        )


def claim(db, identifier):
    key = str(uuid5(NAMESPACE_URL, identifier))
    if db.get(InternalReceipt, (BUSINESS, key)):
        return False
    db.add(
        InternalReceipt(
            tenant=BUSINESS, event_id=key, payload_hash=digest(identifier), response={}
        )
    )
    db.flush()
    return True


def inbound(db, item):
    message_id = item["id"]
    if not message_id or not claim(db, "in:" + message_id):
        return
    body = item.get("text", {}).get("body", "").strip().upper()
    stamp = int(item["timestamp"])
    job = initial(db)
    if not job:
        if body == "PILOT" and not -30 <= service.now() - stamp <= 600:
            return
        service.accept(
            db,
            DemoEvent(event_id=uuid5(NAMESPACE_URL, message_id), fixture_id="web-lead"),
            SimpleNamespace(daily_session_limit=1, session_seconds=900),
        )
        db.flush()
        job = initial(db)
        if body == "PILOT":
            service.route(db, job.id)
            service.audit(db, job.lead_id, "wa-inquiry")
            return
    lead = service.lock_lead(db, job.lead_id)
    stop = body.strip(".! ") in {
        "STOP",
        "STOPALL",
        "UNSUBSCRIBE",
        "OPT OUT",
        "OPT-OUT",
        "CANCEL",
        "END",
        "QUIT",
    }
    service.suppress(db, lead, "opt-out" if stop else "reply")


def record(db, job, state, uid):
    if not uid or not uid.startswith("wamid.") or len(uid) > 128:
        return
    if job.message_reference and job.message_reference != uid:
        return
    if job.status not in ("unknown", "accepted", "sent", "delivered", "read", "failed"):
        return
    if job.status in ("delivered", "read", "failed") and not (
        job.status == "delivered" and state == "read"
    ):
        return
    if job.status == "sent" and state == "accepted":
        return
    job.message_reference = uid
    job.status = state
    db.execute(update(Attempt).where(Attempt.job_id == job.id).values(outcome=state))
    service.audit(db, job.lead_id, "wa-" + state)
    lead = service.lock_lead(db, job.lead_id)
    if state == "failed":
        for pending in db.scalars(
            service.owned_jobs(db).where(
                Job.lead_id == lead.id, Job.status == "pending"
            )
        ):
            pending.status = "cancelled"
    elif not lead.suppressed and not db.scalar(
        service.owned_jobs(db).where(Job.action == "reminder")
    ):
        # Observe suppression only. No worker or sender can dispatch this reminder.
        db.add(
            Job(
                id=service.uid(),
                lead_id=lead.id,
                action="reminder",
                due_at=service.now() + 45,
            )
        )


def status_event(db, item):
    job = initial(db)
    if not job or not job.attempts:
        return
    uid, state = item["id"], item["status"]
    if state not in ("sent", "delivered", "read", "failed"):
        return
    if job.message_reference != uid and (
        job.message_reference or item.get("biz_opaque_callback_data") != job.lead_id
    ):
        return
    if claim(db, f"status:{uid}:{state}"):
        record(db, job, state, uid)


def webhook(sessions, adapter, secret, verify_token):
    if len(secret) < 24 or len(verify_token) < 24 or secret == verify_token:
        raise ValueError("Missing webhook secrets")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(BodyLimit, limit=65536)

    @app.get("/whatsapp")
    def challenge(request: Request):
        q = request.query_params
        if q.get("hub.mode") != "subscribe" or not hmac.compare_digest(
            q.get("hub.verify_token", "").encode(), verify_token.encode()
        ):
            raise HTTPException(403)
        return PlainTextResponse(q.get("hub.challenge", ""))

    @app.post("/whatsapp")
    async def callback(request: Request):
        raw = await request.body()
        expected = "sha256=" + hmac.digest(secret.encode(), raw, "sha256").hex()
        if not hmac.compare_digest(
            request.headers.get("x-hub-signature-256", "").encode(), expected.encode()
        ):
            raise HTTPException(401)
        try:
            payload = json.loads(raw)
            if payload["object"] != "whatsapp_business_account":
                raise HTTPException(403)
            with transaction(sessions) as db:
                bind(db, adapter)
                for entry in payload["entry"]:
                    if entry["id"] != adapter.waba_id:
                        raise HTTPException(403)
                    for change in entry["changes"]:
                        if change["field"] != "messages":
                            continue
                        value = change["value"]
                        if value["metadata"]["phone_number_id"] != adapter.phone_id:
                            raise HTTPException(403)
                        for message in value.get("messages", []):
                            if message.get("from") == adapter.to:
                                inbound(db, message)
                        for item in value.get("statuses", []):
                            if item.get("recipient_id") == adapter.to:
                                status_event(db, item)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise HTTPException(400) from None
        return {"ok": True}

    return app


def send_once(sessions, adapter):
    # Durable unknown BEFORE network IO. Process death cannot re-arm this job.
    with transaction(sessions) as db:
        bind(db, adapter)
        job = initial(db)
        if not job or job.status != "pending" or job.attempts:
            return "blocked"
        lead = service.lock_lead(db, job.lead_id)
        if (
            lead.status != "eligible"
            or lead.suppressed
            or not lead.consent
            or lead.consent_evidence["expires_at"] <= service.now()
        ):
            return "blocked"
        action = service.action_for(db, lead, "initial")
        job.attempts = 1
        job.status = "unknown"
        db.add(
            Attempt(
                id=service.uid(),
                job_id=job.id,
                number=1,
                outcome="unknown",
                occurred_at=service.now(),
            )
        )
        service.audit(db, lead.id, "wa-submission")
    try:
        uid = adapter.send(action)
    except Rejected:
        with transaction(sessions) as db:
            job = initial(db)
            if job.status == "unknown":
                job.status = "failed"
                db.execute(
                    update(Attempt)
                    .where(Attempt.job_id == job.id)
                    .values(outcome="failed")
                )
                service.audit(db, job.lead_id, "wa-failed")
            return job.status
    with transaction(sessions) as db:
        job = initial(db)
        if uid:
            record(db, job, "accepted", uid)
        return job.status


def main():
    cfg = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False)
    adapter = WhatsApp(
        cfg["WA_PHONE_ID"], cfg["WA_WABA_ID"], cfg["WA_TO"], cfg["WA_ACCESS_TOKEN"]
    )
    url = "sqlite:///" + (ROOT / "whatsapp.db").as_posix()
    if sys.argv[1:] == ["listen"]:
        config = Config(str(ROOT.parent / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
    engine, sessions = connect(url, business_id=BUSINESS)
    try:
        if sys.argv[1:] == ["listen"]:
            api = webhook(
                sessions, adapter, cfg["WA_APP_SECRET"], cfg["WA_VERIFY_TOKEN"]
            )
            uvicorn.run(
                api, host="127.0.0.1", port=18732, access_log=False, log_level="warning"
            )
        elif sys.argv[1:] == ["status"]:
            with transaction(sessions) as db:
                job = initial(db)
                if not job:
                    print("No signed inquiry")
                else:
                    lead = service.lock_lead(db, job.lead_id)
                    print(
                        "Lead",
                        lead.status,
                        "attempts",
                        job.attempts,
                        "provider ID stored",
                        bool(job.message_reference),
                    )
                    print(
                        [
                            (j.action, j.status)
                            for j in db.scalars(service.owned_jobs(db))
                        ]
                    )
        elif sys.argv[1:] == ["send"]:
            print(TEXT)
            if (
                input(
                    "Approved test sender, free quota and exact message? Enter TEST plus last four digits: "
                )
                == "TEST" + adapter.to[-4:]
            ):
                print(send_once(sessions, adapter))
        else:
            raise ValueError
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - keep secret values out of CLI errors
        raise SystemExit("Sandbox stopped: " + type(exc).__name__) from None
