import json
from dataclasses import replace

import httpx
import pytest
from app import service
from app.hubspot import HubSpot
from app.models import Effect, Job
from app.providers import Action
from sqlalchemy import select
from test_backend import event, route, signed, status
from test_business import Shop, seed

from staging.owner import render
from staging.pilot import overview

fixture = Action("maple", "local", "crm", "happy", "missed-call/fixed")


def test_business_identity_and_owner(app, settings):
    a, b = Shop(settings, "maple"), Shop(settings, "cedar")
    provider = HubSpot("maple", "stub")
    assert provider.email(fixture) == provider.email(
        replace(fixture, lead_id="another")
    )
    other = replace(fixture, business="cedar")
    assert provider.email(fixture) != HubSpot("cedar", "stub").email(other)
    with pytest.raises(ValueError):
        provider.upsert(other, 1)
    with a.client, b.client:
        session, job = seed(a, "56bd3915-3925-46b2-b6c6-d13e295a374f")
        with b.sessions() as db:
            assert overview(db)["captured"] == 0
        with a.sessions.begin() as db:
            db.get(Job, job).status = "failed"
        with a.sessions() as db:
            snapshot = overview(db)
            assert snapshot["failed"] == 1
            page = render(snapshot)
            assert "Review the failed CRM request" in page
            assert session["session_token"] not in page


@pytest.mark.parametrize(("code", "wait"), [(429, 37), (503, 5), (403, None)])
def test_hubspot_errors(code, wait):
    def handle(request):
        assert request.headers["authorization"] == "Bearer stub"
        assert request.method == "GET"
        return httpx.Response(code, headers={"Retry-After": "37"})

    result = HubSpot("maple", "stub", httpx.MockTransport(handle)).upsert(fixture, 1)
    assert result.external_id is None and result.retry_after == wait


def test_lost_create_delayed_lookup_and_replay(app, client, monkeypatch):
    stored = []

    def handle(request):
        if request.method == "POST":
            assert request.url.path.endswith("/batch/upsert")
            payload = json.loads(request.content)["inputs"][0]
            assert payload["idProperty"] == "email"
            stored.append(payload["properties"])
            raise httpx.ReadTimeout("committed, ack lost")
        if visible:
            return httpx.Response(200, json={"id": "7123", "properties": stored[0]})
        return httpx.Response(404)

    visible = False
    adapter = HubSpot("demo", "stub", httpx.MockTransport(handle))
    monkeypatch.setattr(service, "crm", lambda db: adapter)
    body, session = event(client)
    assert client.post("/demo/events", json=body).json()["duplicate"]
    job, _ = route(client, session)
    for _ in range(2):
        assert signed(client, "deliver", {"job_id": job}).json()["status"] == "pending"
        with app.state.sessions.begin() as db:
            assert db.scalar(select(Effect)) is None
            db.get(Job, job).due_at = 0
    visible = True
    for _ in range(2):
        assert signed(client, "deliver", {"job_id": job}).json()["status"] == "sent"
    assert len(stored) == 1
    assert status(client, session)["crm_reference"] == "7123"
    with app.state.sessions() as db:
        assert list(db.scalars(select(Effect.kind))) == ["message"]


def test_contact_collision_is_never_updated():
    def handle(request):
        assert request.method == "GET"
        return httpx.Response(
            200, json={"id": "234", "properties": {"email": provider.email(fixture)}}
        )

    provider = HubSpot("maple", "stub", httpx.MockTransport(handle))
    assert provider.upsert(fixture, 1).external_id is None
    assert not provider.verify_update(fixture, "234")
