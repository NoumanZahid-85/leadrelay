"""Execute the actual n8n Code node source, with a minimal Node harness."""

import json
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from app import dispatch, service
from app.db import connect
from app.models import Effect, Job, Lead
from app.security import signed_headers
from conftest import INTERNAL_KEY, OUTBOUND_KEY, ROOT
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_backend import auth, event, route, signed, status

from staging.runtime import LIMIT, signed_app, tick

SOURCE = "fictional-source-" + "x" * 32
TARGET = SimpleNamespace(
    n8n_ingest_url="http://n8n:5678/webhook/leadrelay-ingest",
    n8n_signing_key=OUTBOUND_KEY,
)


def test_signed_intake_replay(app, settings):
    path = "/demo/events"
    event_id = str(uuid4())
    body = json.dumps({"fixture_id": "missed-call", "event_id": event_id}).encode()
    headers = signed_headers(SOURCE, path, event_id, body)
    with TestClient(signed_app(settings, SOURCE)) as client:
        assert (
            client.post(
                path, content=body, headers={"Content-Type": "application/json"}
            ).status_code
            == 401
        )
        assert (
            client.post(path, content=body + b" ", headers=headers).status_code == 401
        )
        first = client.post(path, content=body, headers=headers).json()
        replay = client.post(path, content=body, headers=headers).json()
        assert replay == {"receipt_id": first["receipt_id"], "duplicate": True}
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 1


def code(name, item, raw=""):
    nodes = json.loads((ROOT / "staging/ingest.json").read_text())["nodes"]
    source = next(n["parameters"]["jsCode"] for n in nodes if n["name"] == name)
    harness = """
    const d=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const run=new (Object.getPrototypeOf(async()=>{}).constructor)('$input','$env','require',d.source);
    run.call({helpers:{getBinaryDataBuffer:async()=>Buffer.from(d.raw)}},
      {first:()=>({json:d.item})},d.env,require).then(r=>console.log(JSON.stringify(r[0].json)));
    """
    data = {
        "source": source,
        "item": item,
        "raw": raw,
        "env": {
            "LEADRELAY_INTERNAL_SIGNING_KEY": INTERNAL_KEY,
            "LEADRELAY_N8N_SIGNING_KEY": OUTBOUND_KEY,
        },
    }
    return json.loads(
        subprocess.check_output(
            ["node", "-e", harness], input=json.dumps(data), text=True, timeout=10
        )
    )


def test_outage_restart_and_recovery(app, client, settings, monkeypatch):
    _, session = event(client)
    job = status(client, session)["jobs"][0]["job_id"]
    clock = [service.now()]
    monkeypatch.setattr(dispatch, "now", lambda: clock[0])
    calls = []

    def ingest(self, url, content, headers, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ConnectError("offline")
        item = {"headers": {k.lower(): v for k, v in headers.items()}}
        assert not code("Verify raw signature", item, content.decode() + " ")["valid"]
        result = code("Verify raw signature", item, content.decode())
        assert result["valid"]
        for name in ("Sign route", "Sign delivery"):
            request = code(name, result)
            result = client.request(
                "POST",
                request["url"].removeprefix("http://api:8000"),
                content=request["raw"],
                headers=request["headers"],
            ).json()
        assert result["status"] == "sent"
        return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", ingest)
    assert tick(app.state.sessions, TARGET)["pending"] == 1
    app.state.engine.dispose()
    engine, sessions = connect(settings.database_url)
    try:
        clock[0] += 59
        tick(sessions, TARGET)
        assert len(calls) == 1
        clock[0] += 1
        assert tick(sessions, TARGET)["sent"] == 1
        with sessions() as db:
            assert db.get(Job, job).dispatch_attempts == 2
            assert sorted(db.scalars(select(Effect.kind))) == ["crm", "message"]
    finally:
        engine.dispose()


def test_worker_stops_retrying(app, client, monkeypatch):
    event(client)

    def down(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.Client, "post", down)
    stamp = service.now()
    for i in range(LIMIT + 2):
        monkeypatch.setattr(dispatch, "now", lambda stamp=stamp: stamp)
        monkeypatch.setattr("staging.runtime.now", lambda stamp=stamp: stamp)
        counts = tick(app.state.sessions, TARGET)
        stamp += 61
    assert counts["exhausted"] == 1
    with app.state.sessions() as db:
        assert db.scalar(select(Job.dispatch_attempts)) == LIMIT


@pytest.mark.parametrize("action", ["reply", "opt-out", "expiry"])
def test_suppress_due_reminder(app, client, action):
    _, session = event(client)
    job, _ = route(client, session)
    reminder = signed(client, "deliver", {"job_id": job}).json()["next_job"]["job_id"]
    if action != "expiry":
        assert client.post(
            "/demo/actions", json={"action": action}, headers=auth(session)
        ).is_success
    with app.state.sessions.begin() as db:
        db.get(Job, reminder).due_at = 0
        if action == "expiry":
            lead = db.get(Lead, session["receipt_id"])
            lead.consent_evidence = {**lead.consent_evidence, "expires_at": 0}
    assert (
        signed(client, "deliver", {"job_id": reminder}).json()["status"] == "cancelled"
    )
    with app.state.sessions() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 1
        )


def test_worker_process_exit_after_claim(app, client, settings):
    import os
    import sys

    event(client)
    # Force termination after the durable claim, before any network request.
    script = """
import os, httpx
from app.db import connect
from staging.runtime import tick
from types import SimpleNamespace
_, sessions = connect(os.environ['DISPOSABLE_TEST_URL'])
httpx.Client.post = lambda *a, **kw: os._exit(42)
tick(sessions, SimpleNamespace(n8n_ingest_url='http://127.0.0.1:1/hook', n8n_signing_key='test'))
"""
    env = {
        **os.environ,
        "DISPOSABLE_TEST_URL": settings.database_url,
        "PYTHONPATH": str(ROOT / "backend"),
    }

    def crash():
        return subprocess.run(
            [sys.executable, "-c", script], check=False, cwd=ROOT, env=env, timeout=20
        ).returncode

    assert crash() == 42
    assert crash() == 0
    with app.state.sessions.begin() as db:
        job = db.scalar(select(Job))
        assert job.dispatch_attempts == 1 and job.status == "pending"
        job.dispatch_after = 0
    assert crash() == 42
    with app.state.sessions() as db:
        assert db.scalar(select(Job.dispatch_attempts)) == 2


def test_timeout_after_committed_mock_send(app, client):
    _, session = event(client)
    job, _ = route(client, session)

    def lose_ack():
        response = signed(client, "deliver", {"job_id": job})
        assert response.json()["status"] == "sent"
        raise httpx.ReadTimeout("lost acknowledgement")

    with pytest.raises(httpx.ReadTimeout):
        lose_ack()
    assert signed(client, "deliver", {"job_id": job}).json()["status"] == "sent"
    with app.state.sessions() as db:
        assert db.get(Job, job).attempts == 1
        assert sorted(db.scalars(select(Effect.kind))) == ["crm", "message"]
