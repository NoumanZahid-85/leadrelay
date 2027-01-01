import secrets
import time
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.models import Attempt, Audit, DailyQuota, Job, Lead, Receipt
from app.providers import CRM, Action, Messaging, MockLedger
from app.security import digest


def uid():
    return str(uuid4())


def now():
    return int(time.time())


def require_owner(db, lead_id):
    receipt = db.get(Receipt, lead_id)
    if receipt is None or receipt.tenant != db.info["business"]:
        raise HTTPException(404, "Lead not found")


def audit(db, lead_id, kind, **details):
    require_owner(db, lead_id)
    db.add(Audit(lead_id=lead_id, kind=kind, occurred_at=now(), details=details))


def owned_leads(db):
    return select(Lead).join(Receipt).where(Receipt.tenant == db.info["business"])


def owned_jobs(db):
    return (
        select(Job)
        .join(Receipt, Receipt.id == Job.lead_id)
        .where(Receipt.tenant == db.info["business"])
    )


def lock_lead(db, lead_id):
    lead = db.scalar(owned_leads(db).where(Lead.id == lead_id).with_for_update())
    if lead is None:
        raise HTTPException(404, "Lead not found")
    return lead


def authorize(db, token):
    lead = db.scalar(owned_leads(db).where(Lead.token_hash == digest(token)).with_for_update())
    if lead is None or lead.expires_at <= now():
        raise HTTPException(401, "Invalid or expired demo session")
    return lead


def accept(db, event, settings):
    payload_hash = digest(event.model_dump_json())
    source = event.fixture_id
    previous = db.scalar(
        select(Receipt).where(
            Receipt.tenant == db.info["business"],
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
    quota = insert(DailyQuota).values(tenant=db.info["business"], day=day, count=1)
    quota = quota.on_conflict_do_update(
        index_elements=[DailyQuota.tenant, DailyQuota.day],
        set_={"count": DailyQuota.count + 1},
        where=DailyQuota.count < settings.daily_session_limit,
    ).returning(DailyQuota.count)
    if db.scalar(quota) is None:
        previous = db.scalar(
            select(Receipt).where(
                Receipt.tenant == db.info["business"],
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
            tenant=db.info["business"],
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
    require_owner(db, lead.id)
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
            "pending": sum(j.status in ("pending", "unknown") for j in jobs),
            "failed": sum(j.status == "failed" for j in jobs),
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


def action_for(db, lead, action):
    require_owner(db, lead.id)
    receipt = db.get(Receipt, lead.id)
    return Action(
        db.info["business"], lead.id, action, lead.scenario, f"{receipt.source}/{receipt.event_id}"
    )


def suppress(db, lead, action):
    require_owner(db, lead.id)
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
    if action == "book":
        MockLedger(db, now()).record(action_for(db, lead, "booking"), "booking")
    for job in db.scalars(select(Job).where(Job.lead_id == lead.id, Job.status == "pending")):
        job.status = "cancelled"
    audit(db, lead.id, action, provider="mock" if action == "book" else "demo")
    return {"status": lead.status}


def route(db, job_id):
    lead_id = db.scalar(owned_jobs(db).with_only_columns(Job.lead_id).where(Job.id == job_id))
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


def messaging(db) -> Messaging:
    return MockLedger(db, now())


def crm(db) -> CRM:
    return db.info.get("crm") or MockLedger(db, now())


def deliver(db, job_id):
    lead_id = db.scalar(owned_jobs(db).with_only_columns(Job.lead_id).where(Job.id == job_id))
    if lead_id is None:
        raise HTTPException(404, "Job not found")
    # Suppression and dispatch share the lead lock. A pilot CRM call can outlive
    # rollback, so every attempt uses the same provider-side identity.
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
        provider = crm(db)
        action = action_for(db, lead, "crm")
        if job.attempts > 1 and db.scalar(
            select(Attempt.id).where(Attempt.job_id == job.id, Attempt.outcome == "crm-unknown")
        ):
            action = replace(action, lookup_only=True)
        result = provider.upsert(action, job.attempts)
        if result.external_id:
            lead.crm_reference = result.external_id
            audit(db, lead.id, "crm-upsert", provider=getattr(provider, "name", "mock"))
        elif result.retry_after is not None and job.attempts < 3:
            outcome = "crm-unknown" if result.uncertain else "temporary"
            delay = max((5, 20)[job.attempts - 1], result.retry_after)
        else:
            outcome = "permanent"
    if outcome in ("temporary", "crm-unknown"):
        job.due_at = now() + delay
        audit(db, lead.id, "retry-scheduled", due_at=job.due_at, attempt=job.attempts)
    elif outcome == "permanent":
        job.status, lead.status = "failed", "staff-review"
        audit(
            db,
            lead.id,
            "staff-review",
            reason="crm-retries-exhausted" if result.retry_after is not None else "crm-permanent",
        )
    elif lead.consent_evidence["expires_at"] <= now():
        outcome, job.status = "cancelled", "cancelled"
        audit(db, lead.id, "expired-before-send")
    else:
        try:
            reference = messaging(db).send(action_for(db, lead, job.action))
        except TimeoutError:
            reference = None
        if not reference:
            outcome, job.status = "unknown", "unknown"
            audit(db, lead.id, "unknown", job_id=job.id)
        else:
            job.message_reference = reference
            complete(db, lead, job)
    db.add(
        Attempt(id=uid(), job_id=job.id, number=job.attempts, outcome=outcome, occurred_at=now())
    )
    return job_result(db, job)


def reconcile(db, request):
    job_id = str(request.job_id)
    lead_id = db.scalar(owned_jobs(db).with_only_columns(Job.lead_id).where(Job.id == job_id))
    if lead_id is None:
        raise HTTPException(404, "Job not found")
    lead = lock_lead(db, lead_id)
    job = db.get(Job, job_id)
    if job.status == "unknown":
        try:
            effect = messaging(db).lookup(action_for(db, lead, job.action))
        except TimeoutError:
            effect = None
        if effect:
            job.message_reference = effect
            # Reconciliation records provider acceptance even after suppression;
            # it must not create future work or overwrite the terminal lead state.
            if lead.suppressed:
                job.status = "sent"
                audit(db, lead.id, "send-confirmed-after-suppression")
            else:
                complete(db, lead, job)
        else:
            audit(db, lead.id, "confirmation-pending", job_id=job.id)
    audit(
        db,
        lead.id,
        "reconciled",
        actor=request.actor,
        reason=request.reason,
        correlation_id=str(request.correlation_id),
    )
    return job_result(db, job)
