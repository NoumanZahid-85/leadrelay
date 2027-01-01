import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from app import service
from app.db import connect
from app.models import Attempt, Audit, Job
from app.whatsapp import BUSINESS, TEXT, WhatsApp
from fastapi.testclient import TestClient
from sqlalchemy import select

from staging.wa import initial, send_once, webhook


@pytest.fixture
def wa(app, settings):
    engine, sessions = connect(settings.database_url, business_id=BUSINESS)
    secret = "a" * 32
    calls = []
    outcome = [200]

    def provider(req):
        calls.append(req)
        body = json.loads(req.content)
        assert body["to"] == "1" * 10 and body["text"]["body"] == TEXT
        assert body["type"] == "text" and req.url.host == "graph.facebook.com"
        if outcome[0] == 0:
            raise httpx.ReadTimeout("lost acknowledgement")
        return httpx.Response(outcome[0], json={"messages": [{"id": "wamid.test"}]})

    adapter = WhatsApp(
        "123456", "654321", "1" * 10, "t" * 32, httpx.MockTransport(provider)
    )
    with TestClient(webhook(sessions, adapter, secret, "v" * 32)) as client:

        def post(
            messages=None, statuses=None, phone="123456", account="654321", bad=False
        ):
            data = {
                "metadata": {"phone_number_id": phone},
                "messages": messages or [],
                "statuses": statuses or [],
            }
            raw = json.dumps(
                {
                    "object": "whatsapp_business_account",
                    "entry": [
                        {
                            "id": account,
                            "changes": [{"field": "messages", "value": data}],
                        }
                    ],
                }
            ).encode()
            sig = hmac.digest(secret.encode(), raw, "sha256").hex()
            return client.post(
                "/whatsapp",
                content=raw + (b" " if bad else b""),
                headers={"X-Hub-Signature-256": "sha256=" + sig},
            )

        def inbound(body="PILOT", uid="in1", recipient=adapter.to, age=0, **kw):
            return post(
                [
                    {
                        "from": recipient,
                        "id": uid,
                        "timestamp": str(service.now() - age),
                        "text": {"body": body},
                    }
                ],
                **kw,
            )

        def status(state, uid="wamid.test", **extra):
            return post(
                statuses=[
                    {"id": uid, "status": state, "recipient_id": adapter.to, **extra}
                ]
            )

        yield SimpleNamespace(
            client=client,
            inbound=inbound,
            status=status,
            send=lambda: send_once(sessions, adapter),
            sessions=sessions,
            calls=calls,
            outcome=outcome,
        )
    engine.dispose()


def test_challenge_signature_and_identity(wa):
    query = {
        "hub.mode": "subscribe",
        "hub.challenge": "123",
        "hub.verify_token": "v" * 32,
    }
    assert wa.client.get("/whatsapp", params=query).text == "123"
    query["hub.verify_token"] = "bad"
    assert wa.client.get("/whatsapp", params=query).status_code == 403
    assert wa.client.post("/whatsapp", content=b"{}").status_code == 401
    assert wa.inbound(bad=True).status_code == 401
    assert wa.inbound(phone="other").status_code == 403
    assert wa.inbound(account="other").status_code == 403
    wa.inbound(recipient="2" * 10)
    wa.inbound(age=1000)
    assert wa.send() == "blocked" and not wa.calls


@pytest.mark.parametrize(
    ("body", "state"), [("Thanks", "replied"), ("STOP", "opted-out")]
)
def test_delivery_reply_and_replays(wa, body, state):
    for _ in range(2):
        assert wa.inbound().status_code == 200
    assert wa.send() == "accepted"
    wa.status("delivered", uid="wamid.unrelated")
    with wa.sessions() as db:
        assert initial(db).status == "accepted"
    for _ in range(2):
        wa.status("delivered").raise_for_status()
        wa.inbound(body, "in2").raise_for_status()
    wa.status("sent")
    assert wa.send() == "blocked" and len(wa.calls) == 1
    with wa.sessions() as db:
        job = initial(db)
        assert job.message_reference == "wamid.test" and job.status == "delivered"
        assert db.scalar(select(Attempt.outcome)) == "delivered"
        assert (
            db.scalar(select(Job.status).where(Job.action == "reminder")) == "cancelled"
        )
        lead = service.lock_lead(db, job.lead_id)
        assert lead.status == state and lead.suppressed
        assert lead.consent == (state != "opted-out")
        kinds = list(db.scalars(select(Audit.kind)))
        assert kinds.count("wa-delivered") == 1 and kinds.count("wa-inquiry") == 1


def test_failed_callback_cancels_followup(wa):
    wa.inbound()
    assert wa.send() == "accepted"
    wa.status("failed")
    assert wa.send() == "blocked"
    with wa.sessions() as db:
        assert initial(db).status == "failed"
        assert (
            db.scalar(select(Job.status).where(Job.action == "reminder")) == "cancelled"
        )


def test_timeout_restart_and_signed_recovery(wa):
    wa.outcome[0] = 0
    wa.inbound()
    assert wa.send() == "unknown"
    wa.sessions.kw["bind"].dispose()
    assert wa.send() == "blocked" and len(wa.calls) == 1
    wa.status("delivered", biz_opaque_callback_data="wrong")
    with wa.sessions() as db:
        assert initial(db).status == "unknown"
    wa.inbound("STOP", "in2")
    tag = json.loads(wa.calls[0].content)["biz_opaque_callback_data"]
    wa.status("delivered", biz_opaque_callback_data=tag)
    with wa.sessions() as db:
        assert initial(db).status == "delivered"
        assert len(list(db.scalars(select(Job)))) == 1
        assert service.lock_lead(db, tag).status == "opted-out"


def test_stop_before_send(wa):
    wa.inbound()
    wa.inbound("STOP", "in2")
    assert wa.send() == "blocked" and not wa.calls


def test_concurrent_send(wa):
    wa.inbound()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: wa.send(), range(2)))
    assert sorted(results) == ["accepted", "blocked"] and len(wa.calls) == 1


def test_rejection_never_retried(wa):
    wa.outcome[0] = 400
    wa.inbound()
    assert wa.send() == "failed"
    assert wa.send() == "blocked" and len(wa.calls) == 1
