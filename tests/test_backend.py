import json
import time
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.config import Settings
from app.dispatch import dispatch_pending
from app.main import create_app
from app.models import Attempt, DailyQuota, Effect, Job, Lead, Receipt
from app.security import signed_headers
from conftest import INTERNAL_KEY, ROOT
from sqlalchemy import func, select


def event(client, scenario="happy", **extra):
    body = {
        "event_id": str(uuid4()),
        "fixture_id": "web-lead",
        "scenario": scenario,
        **extra,
    }
    response = client.post("/demo/events", json=body)
    assert response.status_code == 202, response.text
    return body, response.json()


def auth(session):
    return {"Authorization": f"Bearer {session['session_token']}"}


def status(client, session):
    response = client.get("/demo/status", headers=auth(session))
    assert response.status_code == 200, response.text
    return response.json()


def signed(client, endpoint, body, event_id=None, stamp=None):
    path = f"/internal/{endpoint}"
    raw = json.dumps(body, separators=(",", ":")).encode()
    headers = signed_headers(INTERNAL_KEY, path, event_id or str(uuid4()), raw, stamp)
    return client.post(path, content=raw, headers=headers)


def route(client, session):
    job = status(client, session)["jobs"][0]["job_id"]
    response = signed(client, "route", {"job_id": job})
    assert response.status_code == 200, response.text
    return job, response.json()


def test_health_does_not_require_database(settings):
    app = create_app(settings)
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert (
            client.post(
                "/demo/events",
                json={"event_id": str(uuid4()), "fixture_id": "web-lead"},
            ).status_code
            == 503
        )


def test_receipt_duplicate_conflict_and_capability(client, app):
    body, session = event(client)
    repeated = client.post("/demo/events", json=body)
    assert repeated.status_code == 202
    assert repeated.json() == {"receipt_id": session["receipt_id"], "duplicate": True}
    assert (
        client.post("/demo/events", json={**body, "scenario": "no-consent"}).status_code
        == 409
    )
    assert client.get("/demo/status").status_code == 401
    assert (
        client.get(
            "/demo/status", headers={"Authorization": "Bearer invented"}
        ).status_code
        == 401
    )
    with app.state.sessions.begin() as db:
        assert db.scalar(select(func.count()).select_from(Receipt)) == 1
        assert db.scalar(select(DailyQuota.count)) == 1
        db.get(Lead, session["receipt_id"]).expires_at = 0
    assert client.get("/demo/status", headers=auth(session)).status_code == 401


@pytest.mark.parametrize(
    "scenario",
    ["no-consent", "expired-consent", "unsupported-area", "ambiguous", "after-hours"],
)
def test_staff_review_never_sends(client, app, scenario):
    _, session = event(client, scenario)
    job, result = route(client, session)
    assert result["route"] == "staff-review"
    assert signed(client, "deliver", {"job_id": job}).json()["status"] == "cancelled"
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Effect)) == 0


def test_happy_flow_idempotency_reminder_and_reply(client, app):
    _, session = event(client)
    job, result = route(client, session)
    assert result["route"] == "eligible"
    delivery = signed(client, "deliver", {"job_id": job}).json()
    assert delivery["status"] == "sent"
    kinds = [entry["kind"] for entry in status(client, session)["timeline"]]
    assert kinds == ["accepted", "eligible", "crm-upsert", "sent"]
    reminder = delivery["next_job"]
    replay = signed(client, "deliver", {"job_id": job}).json()
    assert replay["status"] == "sent"
    assert replay["next_job"] == reminder
    assert (
        signed(client, "deliver", {"job_id": reminder["job_id"]}).json()["status"]
        == "pending"
    )
    response = client.post(
        "/demo/actions", json={"action": "reply"}, headers=auth(session)
    )
    assert response.json()["status"] == "replied"
    with app.state.sessions.begin() as db:
        db.get(Job, reminder["job_id"]).due_at = 0
    assert (
        signed(client, "deliver", {"job_id": reminder["job_id"]}).json()["status"]
        == "cancelled"
    )
    with app.state.sessions() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 1
        )


@pytest.mark.parametrize(
    "scenario,delay", [("crm-transient", 5), ("crm-rate-limit", 10)]
)
def test_bounded_retry(client, app, scenario, delay):
    _, session = event(client, scenario)
    job, _ = route(client, session)
    before = int(time.time())
    first = signed(client, "deliver", {"job_id": job}).json()
    assert first["status"] == "pending"
    assert first["due_at"] >= before + delay
    signed(client, "deliver", {"job_id": job})
    with app.state.sessions() as db:
        assert db.get(Job, job).attempts == 1
    for expected in ("pending", "sent"):
        with app.state.sessions.begin() as db:
            db.get(Job, job).due_at = 0
        assert signed(client, "deliver", {"job_id": job}).json()["status"] == expected
    with app.state.sessions() as db:
        assert db.get(Job, job).attempts == 3
        assert db.scalar(select(func.count()).select_from(Attempt)) == 3


def test_permanent_failure(client):
    _, session = event(client, "crm-permanent")
    job, _ = route(client, session)
    assert signed(client, "deliver", {"job_id": job}).json()["status"] == "failed"
    assert status(client, session)["status"] == "staff-review"


@pytest.mark.parametrize("suppress", [False, True])
def test_unknown_is_reconciled_without_resending(client, app, suppress):
    _, session = event(client, "send-unknown")
    job, _ = route(client, session)
    assert signed(client, "deliver", {"job_id": job}).json()["status"] == "unknown"
    assert signed(client, "deliver", {"job_id": job}).json()["status"] == "unknown"
    if suppress:
        client.post("/demo/actions", json={"action": "opt-out"}, headers=auth(session))
    result = signed(
        client,
        "reconcile",
        {
            "job_id": job,
            "actor": "n8n-error",
            "reason": "simulated timeout",
            "correlation_id": str(uuid4()),
        },
    )
    assert result.json()["status"] == "sent"
    assert ("next_job" in result.json()) is not suppress
    snapshot = status(client, session)
    assert snapshot["status"] == ("opted-out" if suppress else "contacted")
    assert snapshot["counts"]["pending"] == (0 if suppress else 1)
    with app.state.sessions() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 1
        )


def test_signatures_replay_and_path_binding(client):
    _, session = event(client)
    job = status(client, session)["jobs"][0]["job_id"]
    body, event_id = {"job_id": job}, str(uuid4())
    assert client.post("/internal/route", json=body).status_code == 401
    assert (
        signed(client, "route", body, stamp=int(time.time()) - 301).status_code == 401
    )
    first = signed(client, "route", body, event_id)
    assert signed(client, "route", body, event_id).json() == first.json()
    assert signed(client, "deliver", body, event_id).status_code == 409
    raw = json.dumps(body).encode()
    headers = signed_headers(INTERNAL_KEY, "/internal/route", str(uuid4()), raw)
    assert (
        client.post("/internal/deliver", content=raw, headers=headers).status_code
        == 401
    )


def test_body_limits_and_validation(client):
    assert client.post("/demo/events", content=b"x" * 4097).status_code == 413
    assert (
        client.post(
            "/demo/events", content=iter([b"x" * 2100, b"x" * 2100])
        ).status_code
        == 413
    )
    assert (
        client.post(
            "/demo/events",
            json={
                "event_id": str(uuid4()),
                "fixture_id": "web-lead",
                "phone": "arbitrary",
            },
        ).status_code
        == 422
    )
    raw = b"{invalid"
    headers = signed_headers(INTERNAL_KEY, "/internal/route", str(uuid4()), raw)
    assert (
        client.post("/internal/route", content=raw, headers=headers).status_code == 422
    )


def test_daily_quota_and_action_limits(client, settings):
    settings.daily_session_limit = 1
    _, session = event(client)
    assert (
        client.post(
            "/demo/events", json={"event_id": str(uuid4()), "fixture_id": "web-lead"}
        ).status_code
        == 429
    )
    for _ in range(10):
        assert (
            client.post(
                "/demo/actions", json={"action": "duplicate"}, headers=auth(session)
            ).status_code
            == 200
        )
    assert (
        client.post(
            "/demo/actions", json={"action": "duplicate"}, headers=auth(session)
        ).status_code
        == 429
    )


def test_n8n_outage_keeps_pending(client, app, settings, monkeypatch):
    _, session = event(client)
    settings.n8n_ingest_url = "https://example.invalid/webhook/leadrelay-ingest"

    def offline(*args, **kwargs):
        raise httpx.ConnectError("simulated offline")

    monkeypatch.setattr(httpx.Client, "post", offline)
    dispatch_pending(app.state.sessions, settings)
    snapshot = status(client, session)
    assert snapshot["jobs"][0]["status"] == "pending"
    with app.state.sessions() as db:
        assert db.get(Job, snapshot["jobs"][0]["job_id"]).dispatch_attempts == 1


def test_slow_ingest_acknowledgements_fit_a_bounded_dispatch_batch(
    client, app, settings, monkeypatch
):
    from app import dispatch

    for _ in range(3):
        event(client)
    settings.n8n_ingest_url = "https://example.invalid/webhook/leadrelay-ingest"
    clock, accepted = [0.0], []

    class SlowIngest:
        def __init__(self, *, timeout, **kwargs):
            self.timeout = httpx.Timeout(timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            timeout = httpx.Timeout(kwargs.get("timeout", self.timeout))
            latency = 5
            if timeout.read < latency:
                clock[0] += timeout.read
                raise httpx.ReadTimeout("Synthetic delayed acknowledgement")
            clock[0] += latency
            accepted.append(json.loads(kwargs["content"]))
            return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(dispatch.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(httpx, "Client", SlowIngest)
    dispatch_pending(app.state.sessions, settings)
    assert len(accepted) == 2
    assert clock[0] == 10
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Job).where(Job.status == "pending")) == 3


def test_booking_and_session_isolation(client):
    _, first = event(client)
    _, second = event(client)
    response = client.post(
        "/demo/actions", json={"action": "book"}, headers=auth(first)
    )
    assert response.json()["status"] == "booked"
    assert status(client, second)["status"] == "accepted"
    assert (
        client.post(
            "/demo/actions",
            json={"action": "reply", "lead_id": second["receipt_id"]},
            headers=auth(first),
        ).status_code
        == 422
    )


def test_demo_disabled(client, settings):
    settings.demo_enabled = False
    assert (
        client.post(
            "/demo/events", json={"event_id": str(uuid4()), "fixture_id": "web-lead"}
        ).status_code
        == 503
    )


def test_provider_modes_fail_closed():
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            internal_signing_key="a" * 32,
            n8n_signing_key="b" * 32,
            messaging_mode="live",
        )


def test_migration_matches_models(app, settings):
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    command.check(config)
