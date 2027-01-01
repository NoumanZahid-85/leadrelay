import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from app import service
from app.main import create_app
from app.models import Alert, Audit, Effect, Job, Lead
from app.providers import CRMResult
from app.security import signed_headers, verify
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_backend import event, route, signed, status

from staging.runtime import LIMIT, tick


class Shop:
    def __init__(self, settings, name):
        self.source = uuid4().hex
        self.settings = settings.model_copy(
            update={
                "business_id": name,
                "internal_signing_key": uuid4().hex,
                "n8n_signing_key": uuid4().hex,
                "daily_session_limit": 1,
            }
        )
        self.client = TestClient(create_app(self.settings, intake_key=self.source))
        self.sessions = self.client.app.state.sessions

    def post(self, path, data, key=None, identity=None):
        raw = json.dumps(data).encode()
        headers = signed_headers(
            key or self.settings.internal_signing_key,
            path,
            identity or str(uuid4()),
            raw,
        )
        return self.client.request("POST", path, content=raw, headers=headers)

    def intake(self, identity):
        return self.post(
            "/demo/events",
            {"event_id": identity, "fixture_id": "web-lead"},
            self.source,
            identity,
        )


@pytest.fixture
def shops(app, settings):
    a, b = Shop(settings, "maple"), Shop(settings, "cedar")
    with a.client, b.client:
        yield a, b


def seed(shop, identity):
    session = shop.intake(identity).raise_for_status().json()
    job = status(shop.client, session)["jobs"][0]["job_id"]
    return session, job


def test_identity_and_cross_business_access(shops):
    a, b = shops
    with pytest.raises(ValueError):
        create_app(a.settings)
    ident = str(uuid4())
    body = {"event_id": ident, "fixture_id": "web-lead"}
    assert a.post("/demo/events", body, b.source, ident).status_code == 401
    assert (
        a.post("/demo/events", {**body, "tenant": "cedar"}, a.source, ident).status_code
        == 422
    )
    first, j1 = seed(a, ident)
    second, j2 = seed(b, ident)
    assert first["receipt_id"] != second["receipt_id"]
    assert a.intake(ident).json()["duplicate"]
    wrong = {"Authorization": "Bearer " + first["session_token"], "X-Tenant": "maple"}
    assert b.client.get("/demo/status", headers=wrong).status_code == 401
    assert (
        b.client.post(
            "/demo/actions", headers=wrong, json={"action": "book"}
        ).status_code
        == 401
    )
    for path, payload in [
        ("route", {"job_id": j1}),
        ("deliver", {"job_id": j1}),
        ("callback", {"lead_id": first["receipt_id"], "action": "book"}),
        (
            "reconcile",
            {"job_id": j1, "actor": "owner", "reason": "test", "correlation_id": ident},
        ),
    ]:
        assert b.post("/internal/" + path, payload).status_code == 404
    assert (
        b.post(
            "/internal/route", {"job_id": j2}, a.settings.internal_signing_key
        ).status_code
        == 401
    )
    assert status(a.client, first)["status"] == "accepted"
    with b.sessions() as db:
        foreign = db.get(Lead, first["receipt_id"])
        for op in (
            lambda: service.status(db, foreign),
            lambda: service.suppress(db, foreign, "book"),
            lambda: service.audit(db, foreign.id, "forbidden"),
        ):
            with pytest.raises(HTTPException) as denied:
                op()
            assert denied.value.status_code == 404
    for shop, job in [(a, j1), (b, j2)]:
        assert (
            shop.post("/internal/route", {"job_id": job}, identity=ident).json()[
                "job_id"
            ]
            == job
        )
    assert a.post(
        "/internal/callback", {"lead_id": first["receipt_id"], "action": "book"}
    ).is_success
    assert status(b.client, second)["status"] == "eligible"
    with b.sessions() as db:
        assert list(db.scalars(select(Effect.key))) == [
            "maple:" + first["receipt_id"] + ":booking"
        ]
        assert list(db.scalars(select(Audit.lead_id).where(Audit.kind == "book"))) == [
            first["receipt_id"]
        ]


def test_reminder_worker_and_alert_isolation(shops, monkeypatch):
    a, b = shops
    reminders = []
    for shop in shops:
        _, job = seed(shop, str(uuid4()))
        shop.post("/internal/route", {"job_id": job}).raise_for_status()
        result = shop.post("/internal/deliver", {"job_id": job}).json()
        reminders.append(result["next_job"]["job_id"])
    assert b.post("/internal/deliver", {"job_id": reminders[0]}).status_code == 404
    with a.sessions.begin() as db:
        for reminder in reminders:
            db.get(Job, reminder).due_at = 0
        db.get(Job, reminders[1]).dispatch_attempts = LIMIT
    sent = []

    def capture(self, url, content, headers, **kwargs):
        verify(a.settings.n8n_signing_key, "/hook", httpx.Headers(headers), content)
        sent.append(json.loads(content)["job_id"])
        return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", capture)
    for shop in shops:
        shop.settings.n8n_ingest_url = "https://example.invalid/hook"
    with pytest.raises(ValueError):
        tick(a.sessions, b.settings)
    counts = tick(a.sessions, a.settings)
    assert counts["pending"] == counts["sent"] == 1 and counts["exhausted"] == 0
    assert sent == reminders[:1]
    with a.sessions() as db:
        assert db.scalar(select(Alert)) is None
    for _ in range(2):
        assert tick(b.sessions, b.settings)["exhausted"] == 1
    with b.sessions() as db:
        assert list(db.scalars(select(Alert.job_id))) == reminders[1:]
    assert sent == reminders[:1]


def test_independent_confirmation_without_resend(app, client, monkeypatch):
    # Separate in-memory provider state, no Effect row for the message.
    class Remote:
        calls = 0
        visible = False

        def send(self, action):
            self.calls += 1
            self.key = action.key
            raise TimeoutError

        def lookup(self, action):
            assert self.key == action.key
            return "test-provider-42" if self.visible else None

    remote = Remote()
    monkeypatch.setattr(service, "messaging", lambda db: remote)
    _, session = event(client)
    job, _ = route(client, session)
    check = {
        "job_id": job,
        "actor": "n8n-error",
        "reason": "timeout",
        "correlation_id": str(uuid4()),
    }
    for _ in range(2):
        assert signed(client, "deliver", {"job_id": job}).json()["status"] == "unknown"
    assert signed(client, "reconcile", check).json()["status"] == "unknown"
    assert status(client, session)["counts"]["pending"] == 1
    assert tick(app.state.sessions, SimpleNamespace(n8n_ingest_url=""))["unknown"] == 1
    remote.visible = True
    assert signed(client, "reconcile", check).json()["status"] == "sent"
    assert remote.calls == 1
    assert (
        status(client, session)["crm_reference"] == "mock-crm-" + session["receipt_id"]
    )
    with app.state.sessions() as db:
        assert db.get(Job, job).message_reference == "test-provider-42"
        assert db.scalar(select(Alert.reason)) == "unknown"
        assert list(db.scalars(select(Effect.kind))) == ["crm"]


def test_persistent_throttle_stops_and_alerts(app, client, monkeypatch):
    calls = []

    def throttle(action, attempt):
        calls.append(action.key)
        return CRMResult(retry_after=30)

    monkeypatch.setattr(service, "crm", lambda db: SimpleNamespace(upsert=throttle))
    _, session = event(client)
    job, _ = route(client, session)
    for expected in ("pending", "pending", "failed", "failed"):
        before = service.now()
        result = signed(client, "deliver", {"job_id": job}).json()
        assert result["status"] == expected
        if expected == "pending":
            assert result["due_at"] >= before + 30
            with app.state.sessions.begin() as db:
                db.get(Job, job).due_at = 0
    assert len(calls) == 3 and len(set(calls)) == 1
    for _ in range(2):
        assert (
            tick(app.state.sessions, SimpleNamespace(n8n_ingest_url=""))["failed"] == 1
        )
    with app.state.sessions() as db:
        assert list(db.scalars(select(Alert.reason))) == ["failed"]
        assert db.scalar(select(Effect)) is None


def test_existing_demo_keys_survive_migration(settings):
    from alembic import command
    from alembic.config import Config
    from app.db import connect
    from conftest import ROOT
    from sqlalchemy import text

    config = Config(str(ROOT / "backend/alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "0001")
    engine, _ = connect(settings.database_url)
    try:
        with engine.begin() as db:
            db.execute(
                text("INSERT INTO daily_quota (day,count) VALUES ('2026-01-01',7)")
            )
            db.execute(
                text(
                    "INSERT INTO internal_receipts (event_id,payload_hash,response) VALUES ('old','hash','{}')"
                )
            )
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert db.execute(text("SELECT tenant,count FROM daily_quota")).one() == (
                "demo",
                7,
            )
            assert db.execute(
                text("SELECT tenant,event_id FROM internal_receipts")
            ).one() == ("demo", "old")
    finally:
        engine.dispose()
