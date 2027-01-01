"""Bounded, opportunistic outbox delivery. No timer or persistent worker."""

import json
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from app.models import Job
from app.security import signed_headers
from app.service import now, owned_jobs


def dispatch_pending(sessions, settings, *, limit=None):
    if not settings.n8n_ingest_url:
        return
    # Claim a small batch before network IO. dispatch_after is a recoverable lease;
    # the backend job and provider keys make repeated n8n deliveries harmless.
    with sessions.begin() as db:
        if db.info["business"] != getattr(settings, "business_id", "demo"):
            raise ValueError("Dispatch business mismatch")
        due = owned_jobs(db).where(
            Job.status == "pending", Job.due_at <= now(), Job.dispatch_after <= now()
        )
        if limit is not None:
            due = due.where(Job.dispatch_attempts < limit)
        jobs = db.scalars(
            due.order_by(Job.due_at).limit(3).with_for_update(of=Job, skip_locked=True)
        ).all()
        batch = []
        for job in jobs:
            job.dispatch_attempts += 1
            job.dispatch_after = now() + 60
            batch.append((job.id, job.lead_id))
    if not batch:
        return
    path = urlsplit(settings.n8n_ingest_url).path
    # Signature verification can cold-start the external n8n runner. Allow its
    # acknowledgement to arrive without holding up an entire recovery batch.
    deadline = time.monotonic() + 10
    with httpx.Client(timeout=httpx.Timeout(8, connect=3), follow_redirects=False) as client:
        for job_id, lead_id in batch:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            body = json.dumps(
                {"job_id": job_id, "lead_id": lead_id}, separators=(",", ":")
            ).encode()
            headers = signed_headers(settings.n8n_signing_key, path, str(uuid4()), body)
            try:
                client.post(
                    settings.n8n_ingest_url,
                    content=body,
                    headers=headers,
                    timeout=httpx.Timeout(min(8, remaining), connect=min(3, remaining)),
                ).raise_for_status()
            except httpx.HTTPError:
                # Work stays pending, including uncertain webhook acceptance. A later
                # event or signed owner recovery may dispatch the same job again.
                continue
