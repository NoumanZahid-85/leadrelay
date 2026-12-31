"""Real PostgreSQL races; skipped by the default SQLite suite."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from app import service
from app.models import Attempt, DailyQuota, Effect, Job, Receipt
from app.security import signed_headers
from conftest import INTERNAL_KEY
from sqlalchemy import func, select


@pytest.fixture(autouse=True)
def postgres_only(settings):
    if not settings.database_url.startswith("postgresql"):
        pytest.skip("Run scripts/test-postgres.ps1 for PostgreSQL concurrency checks")


def seed(app, client):
    response = client.post(
        "/demo/events", json={"event_id": str(uuid4()), "fixture_id": "missed-call"}
    )
    assert response.status_code == 202
    lead_id = response.json()["receipt_id"]
    with app.state.sessions.begin() as db:
        job_id = db.scalar(select(Job.id).where(Job.lead_id == lead_id))
        service.route(db, job_id)
    return lead_id, job_id


def test_concurrent_receipts_commit_once(client, app):
    body = {"event_id": str(uuid4()), "fixture_id": "missed-call"}
    start = Barrier(8)

    def accept(_):
        start.wait(timeout=10)
        response = client.post("/demo/events", json=body)
        assert response.status_code == 202
        return response.json()

    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(accept, range(8)))
    assert len({result["receipt_id"] for result in results}) == 1
    assert sum("session_token" in result for result in results) == 1
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Receipt)) == 1
        assert db.scalar(select(func.count()).select_from(Job)) == 1
        assert db.scalar(select(DailyQuota.count)) == 1


def test_concurrent_signed_delivery_replay_commits_once(client, app):
    _, job_id = seed(app, client)
    path = "/internal/deliver"
    body = json.dumps({"job_id": job_id}).encode()
    headers = signed_headers(INTERNAL_KEY, path, str(uuid4()), body)
    start = Barrier(8)

    def deliver(_):
        start.wait(timeout=10)
        response = client.post(path, content=body, headers=headers)
        assert response.status_code == 200
        return response.json()

    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(deliver, range(8)))
    assert all(result == results[0] for result in results)
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 1
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count()).select_from(Job).where(Job.action == "reminder")
            )
            == 1
        )


@pytest.mark.parametrize("first", ["reply", "deliver"])
def test_delivery_and_suppression_share_lead_lock(client, app, first):
    lead_id, job_id = seed(app, client)
    entered = Event()

    def operation(db, action):
        if action == "reply":
            return service.suppress(db, service.lock_lead(db, lead_id), "reply")
        return service.deliver(db, job_id)

    def contender():
        with app.state.sessions.begin() as db:
            entered.set()
            return operation(db, "deliver" if first == "reply" else "reply")

    with ThreadPoolExecutor(max_workers=1) as workers:
        with app.state.sessions.begin() as db:
            operation(db, first)
            future = workers.submit(contender)
            assert entered.wait(timeout=5)
            # While the first transaction holds the lead lock, the other cannot commit.
            with pytest.raises(TimeoutError):
                future.result(timeout=0.2)
        result = future.result(timeout=10)
    assert result["status"] == ("cancelled" if first == "reply" else "replied")
    with app.state.sessions() as db:
        assert db.scalar(
            select(func.count()).select_from(Effect).where(Effect.kind == "message")
        ) == (0 if first == "reply" else 1)
        assert (
            db.scalar(
                select(func.count()).select_from(Job).where(Job.status == "pending")
            )
            == 0
        )


def test_rolled_back_delivery_is_recoverable(client, app):
    _, job_id = seed(app, client)
    with app.state.sessions() as db:
        assert service.deliver(db, job_id)["status"] == "sent"
        db.rollback()  # Same release behavior as losing the database connection.
    with app.state.sessions.begin() as db:
        assert service.deliver(db, job_id)["status"] == "sent"
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 1
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 1
        )
