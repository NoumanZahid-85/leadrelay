"""Run only against the local Docker Desktop engine. No project .env files."""

import json
import os
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
from app.security import signed_headers


def smoke(key):
    path = "/demo/events"
    event = str(uuid4())
    raw = json.dumps({"event_id": event, "fixture_id": "missed-call"}).encode()
    headers = signed_headers(key, path, event, raw)
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as api:
        result = api.post(path, content=raw, headers=headers).raise_for_status().json()
        assert api.post(path, content=raw, headers=headers).json()["duplicate"]
        auth = {"Authorization": "Bearer " + result["session_token"]}
        for _ in range(100):
            snapshot = api.get("/demo/status", headers=auth).raise_for_status().json()
            if snapshot["status"] == "contacted":
                api.post(
                    "/demo/actions", json={"action": "opt-out"}, headers=auth
                ).raise_for_status()
                snapshot = (
                    api.get("/demo/status", headers=auth).raise_for_status().json()
                )
                assert snapshot["counts"]["suppressed"] == 1
                print(
                    "Signed replay, initial mock delivery and reminder cancellation passed."
                )
                return
            time.sleep(2)
    raise TimeoutError("No mock delivery within the smoke window")


def exercise(env):
    def wait_for(read, expected, seconds=145):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if read() == expected:
                return
            time.sleep(2)
        raise TimeoutError(f"Did not reach {expected}")

    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as api:

        def post(path, body, key="LR_SOURCE"):
            raw = json.dumps(body).encode()
            headers = signed_headers(
                env[key], path, body.get("event_id", str(uuid4())), raw
            )
            return (
                api.post(path, content=raw, headers=headers).raise_for_status().json()
            )

        def lead(scenario):
            result = post(
                "/demo/events",
                {
                    "event_id": str(uuid4()),
                    "fixture_id": "web-lead",
                    "scenario": scenario,
                },
            )
            return {"Authorization": "Bearer " + result["session_token"]}

        def status(auth):
            return api.get("/demo/status", headers=auth).raise_for_status().json()

        def cancel(auth):
            api.post(
                "/demo/actions", json={"action": "reply"}, headers=auth
            ).raise_for_status()
            assert status(auth)["counts"]["suppressed"] == 1

        expired = lead("expired-consent")
        uncertain = lead("send-unknown")
        wait_for(lambda: status(expired)["status"], "staff-review")
        wait_for(lambda: status(uncertain)["jobs"][0]["status"], "unknown")
        job = status(uncertain)["jobs"][0]["job_id"]
        assert (
            post("/internal/deliver", {"job_id": job}, "LR_IN")["status"] == "unknown"
        )
        for _ in range(2):
            result = post(
                "/internal/reconcile",
                {
                    "job_id": job,
                    "actor": "owner",
                    "reason": "mock acknowledgement lost",
                    "correlation_id": str(uuid4()),
                },
                "LR_IN",
            )
            assert result["status"] == "sent"
        cancel(uncertain)


def main():
    if sys.argv[1:] not in (["check"], ["quick"], ["smoke"], ["pilot"]):
        raise SystemExit("Choose check, quick, smoke or pilot")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DOCKER_", "COMPOSE_", "LR_"))
    }
    env.update(
        {"LR_" + k: secrets.token_hex(32) for k in ("PASSWORD", "IN", "OUT", "SOURCE")}
    )
    if sys.argv[1] == "pilot":
        from dotenv import dotenv_values

        env["LR_HUBSPOT_KEY"] = dotenv_values(
            ROOT / ".env", encoding="utf-8-sig", interpolate=False
        )["HUBSPOT_SERVICE_KEY"]
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    project = "leadrelay-check-" + secrets.token_hex(6)

    def compose(*args, capture=False):
        return subprocess.run(
            [
                "docker",
                "--host",
                "npipe:////./pipe/dockerDesktopLinuxEngine",
                "compose",
                "-p",
                project,
                "-f",
                "compose.yaml",
                *(["-f", "pilot.yaml"] if sys.argv[1] == "pilot" else []),
                *args,
            ],
            stdout=subprocess.PIPE if capture else None,
            text=True,
            cwd=ROOT,
            env=env,
            check=True,
        ).stdout

    def sql(statement):
        return compose(
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "stage",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            statement,
            capture=True,
        ).strip()

    def probe(name):
        compose("exec", "-T", "api", "python", "local.py", name)

    compose("config", "--quiet")
    if sys.argv[1] in ("quick", "smoke", "pilot"):
        try:
            compose("up", "--build", "--wait", "--wait-timeout", "180")
            if sys.argv[1] == "pilot":
                from owner import render

                report = json.loads(
                    compose("exec", "-T", "api", "python", "pilot.py", capture=True)
                )
                (ROOT / "owner.html").write_text(render(report), encoding="utf-8")
                print(
                    "HubSpot pilot passed. One contact verified by update and search. Mock response seconds",
                    report["response"],
                    "Failures",
                    report["failed"],
                )
                return
            probe("initial")
            if sys.argv[1] == "quick":
                probe("extra")
                totals = sql("""select (select count(*) from receipts where tenant='fictional-shop'),
                    (select count(*) from mock_effects where kind='message'),
                    (select count(*) from mock_effects where kind='crm'),
                    (select count(*) from outbox where status='pending'),
                    (select count(*) from outbox where message_reference is not null)""")
                print("receipts|messages|crm|pending|confirmed references", totals)
                assert totals == "3|2|2|0|2"
                return
            compose("stop", "-t", "3", "n8n")
            started = time.monotonic()
            with ThreadPoolExecutor(1) as pool:
                pending = pool.submit(probe, "initial")
                for _ in range(15):
                    if (
                        sql(
                            "select dispatch_attempts from outbox where status='pending' and action='initial'"
                        )
                        == "1"
                    ):
                        break
                    time.sleep(1)
                else:
                    raise TimeoutError("Worker did not claim during outage")
                compose("restart", "-t", "2", "worker")
                compose("start", "n8n")
                pending.result()
            print(
                "Recovered after n8n outage and worker restart in",
                round(time.monotonic() - started, 1),
                "seconds",
                flush=True,
            )
            probe("extra")
            counts = sql("""select (select count(*) from receipts),
                (select count(*) from mock_effects where kind='crm'),
                (select count(*) from mock_effects where kind='message'),
                (select count(*) from outbox where status='cancelled'),
                (select count(*) from outbox where status='pending'),
                (select count(*) from attempts),
                (select count(*) from mock_effects join leads on leads.id=lead_id where scenario='expired-consent')""")
            print(
                "receipts|crm|messages|cancelled|pending|attempts|expired effects",
                counts,
                flush=True,
            )
            assert counts == "4|3|3|4|0|3|0"

        finally:
            compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    if sys.argv[1:] == ["initial"]:
        smoke(os.environ["INTAKE_KEY"])
    elif sys.argv[1:] == ["extra"]:
        exercise(
            {
                "LR_SOURCE": os.environ["INTAKE_KEY"],
                "LR_IN": os.environ["INTERNAL_SIGNING_KEY"],
            }
        )
    else:
        main()
