import secrets
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.models import Attempt, Audit, DailyQuota, Effect, Job, Lead, Receipt
from app.security import digest


def uid():
    return str(uuid4())


def now():
    return int(time.time())


def audit(db, lead_id, kind, **details):
    db.add(Audit(lead_id=lead_id, kind=kind, occurred_at=now(), details=details))


def lock_lead(db, lead_id):
    lead = db.scalar(select(Lead).where(Lead.id == lead_id).with_for_update())
    if lead is None:
        raise HTTPException(404, "Lead not found")
    return lead


def authorize(db, token):
    lead = db.scalar(select(Lead).where(Lead.token_hash == digest(token)).with_for_update())
    if lead is None or lead.expires_at <= now():
        raise HTTPException(401, "Invalid or expired demo session")
    return lead


def accept(db, event, settings):
    payload_hash = digest(event.model_dump_json())
    source = event.fixture_id
    previous = db.scalar(
        select(Receipt).where(
            Receipt.tenant == "demo",
            Receipt.source == source,
            Receipt.event_id == str(event.event_id),
        )
    )
    if previous:
        if previous.payload_hash != payload_hash:
            raise HTTPException(409, "Event ID already used with different content")
        # Never reveal an existing visitor's capability through an unauthenticated replay.
        return {"receipt_id": previous.id, "duplicate": True}

    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    day = datetime.now(UTC).date().isoformat()
    quota = insert(DailyQuota).values(day=day, count=1)
    quota = quota.on_conflict_do_update(
        index_elements=[DailyQuota.day],
        set_={"count": DailyQuota.count + 1},
        where=DailyQuota.count < settings.daily_session_limit,
    ).returning(DailyQuota.count)
    if db.scalar(quota) is None:
        previous = db.scalar(
            select(Receipt).where(
                Receipt.tenant == "demo",
                Receipt.source == source,
                Receipt.event_id == str(event.event_id),
            )
        )
        if previous:
            if previous.payload_hash != payload_hash:
                raise HTTPException(409, "Event ID already used with different content")
            return {"receipt_id": previous.id, "duplicate": True}
        raise HTTPException(429, "Daily demo limit reached")

    lead_id, token, stamp = uid(), secrets.token_urlsafe(32), now()
    db.add(
        Receipt(
            id=lead_id,
            tenant="demo",
            source=source,
            event_id=str(event.event_id),
            payload_hash=payload_hash,
            received_at=stamp,
        )
    )
    db.flush()
    consent = event.scenario != "no-consent"
    db.add(
        Lead(
            id=lead_id,
            token_hash=digest(token),
            expires_at=stamp + settings.session_seconds,
            fixture=source,
            scenario=event.scenario,
            consent=consent,
            consent_evidence={
                "synthetic": True,
                "source": source,
                "recorded_at": stamp,
                "granted": consent,
                "version": "demo-v1",
                "expires_at": stamp - 1
                if event.scenario == "expired-consent"
                else stamp + settings.session_seconds,
            },
        )
    )
    db.flush()
    job = Job(id=uid(), lead_id=lead_id, action="initial", due_at=stamp)
    db.add(job)
    audit(db, lead_id, "accepted", synthetic=True)
    return {
        "receipt_id": lead_id,
        "session_token": token,
        "expires_at": stamp + settings.session_seconds,
        "duplicate": False,
    }


def status(db, lead):
    jobs = db.scalars(select(Job).where(Job.lead_id == lead.id)).all()
    events = db.scalars(
        select(Audit).where(Audit.lead_id == lead.id).order_by(Audit.occurred_at, Audit.id)
    ).all()
    return {
        "receipt_id": lead.id,
        "alias": "Demo homeowner",
        "synthetic": True,
        "status": lead.status,
        "crm_reference": lead.crm_reference,
        "counts": {
            "receipts": 1,
            "pending": sum(j.status == "pending" for j in jobs),
            "failed": sum(j.status in ("failed", "unknown") for j in jobs),
            "booked": int(lead.status == "booked"),
            "suppressed": sum(j.status == "cancelled" for j in jobs),
        },
        "jobs": [
            {
                "job_id": j.id,
                "action": j.action,
                "status": j.status,
                "due_at": j.due_at,
                "attempts": j.attempts,
            }
            for j in jobs
        ],
        "timeline": [{"kind": e.kind, "at": e.occurred_at, "details": e.details} for e in events],
    }


def suppress(db, lead, action):
    if action == "book" and lead.status == "opted-out":
        raise HTTPException(409, "This demo lead has opted out")
    lead.suppressed = True
    # Terminal opt-out cannot be overwritten by a later booking or reply.
    if lead.status != "opted-out":
        lead.status = {
            "reply": "replied",
            "book": "booked",
            "opt-out": "opted-out",
            "takeover": "staff-review",
        }[action]
    if action == "opt-out":
        lead.consent = False
    # This ledger entry is the mock booking provider's acknowledgement.
    if action == "book" and db.get(Effect, f"{lead.id}:booking") is None:
        db.add(Effect(key=f"{lead.id}:booking", lead_id=lead.id, kind="booking", occurred_at=now()))
    for job in db.scalars(select(Job).where(Job.lead_id == lead.id, Job.status == "pending")):
        job.status = "cancelled"
    audit(db, lead.id, action, provider="mock" if action == "book" else "demo")
    return {"status": lead.status}


def route(db, job_id):
    lead_id = db.scalar(select(Job.lead_id).where(Job.id == job_id))
    if lead_id is None:
        raise HTTPException(404, "Job not found")
    lead = lock_lead(db, lead_id)
    job = db.get(Job, job_id)
    if job.status != "pending" or lead.suppressed:
        return {"route": "duplicate", "job_id": job.id}
    if lead.status == "accepted":
        if (
            not lead.consent
            or lead.consent_evidence["expires_at"] <= now()
            or lead.scenario in ("unsupported-area", "ambiguous", "after-hours")
        ):
            lead.status = "staff-review"
            job.status = "cancelled"
            audit(db, lead.id, "staff-review", reason=lead.scenario)
            return {"route": "staff-review", "job_id": job.id}
        lead.status = "eligible"
        audit(db, lead.id, "eligible")
    return {"route": "eligible", "job_id": job.id, "due_at": job.due_at}


def complete(db, lead, job):
    job.status = "sent"
    lead.status = "contacted"
    audit(db, lead.id, "sent", action=job.action, provider="mock")
    if (
        job.action == "initial"
        and db.scalar(select(Job).where(Job.lead_id == lead.id, Job.action == "reminder")) is None
    ):
        db.add(Job(id=uid(), lead_id=lead.id, action="reminder", due_at=now() + 45))


def job_result(db, job):
    """Include committed follow-up work on replay and reconciliation as well."""
    db.flush()
    result = {"status": job.status, "job_id": job.id, "due_at": job.due_at}
    if job.status == "sent" and job.action == "initial":
        reminder = db.scalar(
            select(Job).where(Job.lead_id == job.lead_id, Job.action == "reminder")
        )
        if reminder and reminder.status == "pending":
            result["next_job"] = {"job_id": reminder.id, "due_at": reminder.due_at}
    return result


def deliver(db, job_id):
    lead_id = db.scalar(select(Job.lead_id).where(Job.id == job_id))
    if lead_id is None:
        raise HTTPException(404, "Job not found")
    # All mock delivery and suppression take the same lead row lock. The transaction
    # is the claim: process death rolls it back. No external send occurs in this phase.
    lead = lock_lead(db, lead_id)
    job = db.get(Job, job_id)
    if job.status != "pending":
        return job_result(db, job)
    if lead.suppressed or not lead.consent or lead.consent_evidence["expires_at"] <= now():
        job.status = "cancelled"
        return {"status": "cancelled", "job_id": job.id}
    if lead.status == "accepted":
        raise HTTPException(409, "Route the lead before delivery")
    if job.due_at > now():
        return {"status": "pending", "job_id": job.id, "due_at": job.due_at}
    job.attempts += 1
    outcome = "sent"
    if job.action == "initial" and lead.crm_reference is None:
        if lead.scenario == "crm-permanent":
            outcome = "permanent"
        elif lead.scenario in ("crm-transient", "crm-rate-limit") and job.attempts < 3:
            outcome = "temporary"
        else:
            lead.crm_reference = f"mock-crm-{lead.id}"
            db.add(Effect(key=f"{lead.id}:crm", lead_id=lead.id, kind="crm", occurred_at=now()))
            audit(db, lead.id, "crm-upsert", provider="mock")
    if outcome == "temporary":
        delay = (5, 20)[job.attempts - 1]
        if lead.scenario == "crm-rate-limit":
            delay = max(delay, 10)  # Simulated provider Retry-After: 10.
        job.due_at = now() + delay
        audit(db, lead.id, "retry-scheduled", due_at=job.due_at, attempt=job.attempts)
    elif outcome == "permanent":
        job.status, lead.status = "failed", "staff-review"
        audit(db, lead.id, "staff-review", reason="crm-permanent")
    else:
        effect_key = f"{lead.id}:{job.action}"
        if db.get(Effect, effect_key) is None:
            db.add(Effect(key=effect_key, lead_id=lead.id, kind="message", occurred_at=now()))
        if lead.scenario == "send-unknown" and job.action == "initial":
            outcome, job.status = "unknown", "unknown"
            audit(db, lead.id, "unknown", job_id=job.id)
        else:
            complete(db, lead, job)
    db.add(
        Attempt(id=uid(), job_id=job.id, number=job.attempts, outcome=outcome, occurred_at=now())
    )
    return job_result(db, job)


def reconcile(db, request):
    job_id = str(request.job_id)
    lead_id = db.scalar(select(Job.lead_id).where(Job.id == job_id))
    if lead_id is None:
        raise HTTPException(404, "Job not found")
    lead = lock_lead(db, lead_id)
    job = db.get(Job, job_id)
    if job.status == "unknown":
        effect = db.get(Effect, f"{lead.id}:{job.action}")
        if effect:
            # Reconciliation records provider acceptance even after suppression;
            # it must not create future work or overwrite the terminal lead state.
            if lead.suppressed:
                job.status = "sent"
                audit(db, lead.id, "send-confirmed-after-suppression")
            else:
                complete(db, lead, job)
        else:
            job.status, lead.status = "failed", "staff-review"
    audit(
        db,
        lead.id,
        "reconciled",
        actor=request.actor,
        reason=request.reason,
        correlation_id=str(request.correlation_id),
    )
    return job_result(db, job)
