"""Operator-only export. No browser credentials and no owner API exposed."""

import json
import os
import time
from datetime import UTC, datetime

import httpx
from app import service
from app.db import connect
from app.hubspot import HubSpot, read_key
from app.security import signed_headers

EVENT = "a07b0cbd-67d3-47cf-9941-b63f69f55ffc"


def overview(db):
    rows = []
    for lead in db.scalars(service.owned_leads(db)):
        state = service.status(db, lead)
        rows.append(
            {k: state[k] for k in ("status", "jobs", "timeline", "crm_reference")}
        )

    def seen(row, kind):
        return next((e["at"] for e in row["timeline"] if e["kind"] == kind), None)

    times = [
        seen(r, "sent") - seen(r, "accepted")
        for r in rows
        if seen(r, "sent") is not None
    ]
    jobs = list(db.scalars(service.owned_jobs(db)))
    alerts = []
    for job in jobs:
        tag = job.id[:8]
        if job.status == "failed":
            alerts.append(f"{tag} — Review the failed CRM request before retrying.")
        elif job.status == "unknown":
            alerts.append(f"{tag} — Confirm delivery with the provider. Do not resend.")
        elif (
            job.status == "pending"
            and job.dispatch_attempts >= 6
            and job.dispatch_after <= service.now()
        ):
            alerts.append(f"{tag} — Check the n8n worker. Dispatch attempts exhausted.")
    return {
        "business": db.info["business"],
        "at": datetime.now(UTC).strftime("%d %b %Y · %H:%M UTC"),
        "captured": len(rows),
        "qualified": sum(seen(r, "eligible") is not None for r in rows),
        "booked": sum(seen(r, "book") is not None for r in rows),
        "response": round(sum(times) / len(times), 1) if times else None,
        "failed": sum(j.status == "failed" for j in jobs),
        "alerts": alerts,
        "rows": rows,
    }


def run():
    business = os.environ["BUSINESS_ID"]
    if os.environ.get("LR_PILOT") != "hubspot" or business != "fictional-shop":
        raise RuntimeError("Use only the disposable pilot")
    path = "/demo/events"
    raw = json.dumps({"fixture_id": "missed-call", "event_id": EVENT}).encode()
    headers = signed_headers(os.environ["INTAKE_KEY"], path, EVENT, raw)
    with httpx.Client(
        base_url="http://127.0.0.1:8000", trust_env=False, timeout=25
    ) as client:
        first = (
            client.post(path, content=raw, headers=headers).raise_for_status().json()
        )
        replay = (
            client.post(path, content=raw, headers=headers).raise_for_status().json()
        )
        if replay != {"receipt_id": first["receipt_id"], "duplicate": True}:
            raise RuntimeError("Replay check failed")
        auth = {"Authorization": "Bearer " + first["session_token"]}
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            status = client.get("/demo/status", headers=auth).raise_for_status().json()
            if status["status"] == "contacted":
                client.post(
                    "/demo/actions", headers=auth, json={"action": "reply"}
                ).raise_for_status()
                break
            if status["status"] == "staff-review":
                raise RuntimeError(
                    "CRM not confirmed. Check sandbox permissions and connectivity."
                )
            time.sleep(1)
        else:
            raise TimeoutError("Pilot timed out")
    engine, sessions = connect(os.environ["DATABASE_URL"], business_id=business)
    try:
        with sessions() as db:
            summary = overview(db)
            lead = service.authorize(db, first["session_token"])
            action = service.action_for(db, lead, "crm")
            external_id = lead.crm_reference
    finally:
        engine.dispose()
    if (
        summary["captured"] != 1
        or summary["qualified"] != 1
        or not external_id
        or not external_id.isdigit()
    ):
        raise RuntimeError("Missing qualified inquiry or HubSpot ID")
    row = summary["rows"][0]
    if {(j["action"], j["status"]) for j in row["jobs"]} != {
        ("initial", "sent"),
        ("reminder", "cancelled"),
    } or row["status"] != "replied":
        raise RuntimeError("Delivery or cancellation check failed")
    adapter = HubSpot(business, read_key("/run/secrets/hubspot"))
    if not adapter.verify_update(action, external_id):
        raise RuntimeError("HubSpot update not verified")
    for _ in range(6):
        if adapter.search(action, external_id):
            print(json.dumps(summary))
            return
        time.sleep(2)
    raise RuntimeError("Unique contact not verified by search")


if __name__ == "__main__":
    run()
