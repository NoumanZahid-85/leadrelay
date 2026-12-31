"""Exercise exported Code nodes in Node.js, not an n8n runtime/import test."""

import base64
import importlib.util
import json
import shutil
import subprocess
from uuid import uuid4

import pytest
from app.security import signed_headers, verify
from conftest import INTERNAL_KEY, OUTBOUND_KEY, ROOT

HARNESS = r"""
const {AsyncFunction} = {AsyncFunction: Object.getPrototypeOf(async function(){}).constructor};
let data = '';
process.stdin.on('data', chunk => data += chunk);
process.stdin.on('end', async () => {
  const args = JSON.parse(data);
  const context = {helpers: {getBinaryDataBuffer: async () => Buffer.from(args.raw || '', 'base64')}};
  try {
    const run = new AsyncFunction('$input', '$env', 'require', args.code);
    const result = await run.call(context, {first:()=>({json:args.input})}, args.env, require);
    process.stdout.write(JSON.stringify({result}));
  } catch (error) { process.stdout.write(JSON.stringify({error:error.message})); }
});
"""


def workflow(slug):
    return json.loads((ROOT / "workflows" / f"{slug}.json").read_text(encoding="utf-8"))


def run_code(slug, name, data, raw=b"", env=None):
    if not shutil.which("node"):
        pytest.skip("Node.js is required for workflow contract checks")
    node = next(node for node in workflow(slug)["nodes"] if node["name"] == name)
    args = {
        "code": node["parameters"]["jsCode"],
        "input": data,
        "raw": base64.b64encode(raw).decode(),
        "env": env
        if env is not None
        else {
            "LEADRELAY_N8N_SIGNING_KEY": OUTBOUND_KEY,
            "LEADRELAY_INTERNAL_SIGNING_KEY": INTERNAL_KEY,
            "LEADRELAY_API_BASE_URL": "https://api.example.invalid",
        },
    }
    result = subprocess.run(
        ["node", "-e", HARNESS],
        input=json.dumps(args),
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    "slug,payload",
    [
        ("ingest-and-route", {"job_id": str(uuid4()), "lead_id": str(uuid4())}),
        ("callback", {"lead_id": str(uuid4()), "action": "reply"}),
    ],
)
def test_raw_signature_and_rejections(slug, payload):
    path = "/webhook/leadrelay-" + (
        "ingest" if slug == "ingest-and-route" else "callback"
    )
    raw = json.dumps(
        payload, indent=2
    ).encode()  # Preserve whitespace; never reserialize to verify.
    headers = {
        k.lower(): v
        for k, v in signed_headers(OUTBOUND_KEY, path, str(uuid4()), raw).items()
    }
    result = run_code(slug, "Verify raw signature", {"headers": headers}, raw)
    assert result["result"][0]["json"]["valid"] is True
    for bad_headers, body in [
        ({}, raw),
        (headers, raw + b" "),
        ({**headers, "x-leadrelay-timestamp": "0"}, raw),
        ({**headers, "x-leadrelay-signature": "v1=" + "0" * 64}, raw),
    ]:
        assert run_code(slug, "Verify raw signature", {"headers": bad_headers}, body)[
            "result"
        ] == [{"json": {"valid": False}}]


@pytest.mark.parametrize(
    "slug,node,path,data",
    [
        ("ingest-and-route", "Sign route", "/internal/route", {"job_id": str(uuid4())}),
        ("follow-up", "Sign delivery", "/internal/deliver", {"job_id": str(uuid4())}),
        (
            "callback",
            "Sign callback",
            "/internal/callback",
            {
                "lead_id": str(uuid4()),
                "action": "reply",
                "inbound_event_id": str(uuid4()),
            },
        ),
        (
            "error",
            "Sign reconciliation",
            "/internal/reconcile",
            {"job_id": str(uuid4()), "reason": "send-unknown"},
        ),
    ],
)
def test_outbound_signature_matches_backend(slug, node, path, data):
    result = run_code(slug, node, data)["result"][0]["json"]
    headers = {k.lower(): v for k, v in result["headers"].items()}
    event = verify(INTERNAL_KEY, path, headers, result["raw"].encode())
    assert result["url"] == "https://api.example.invalid" + path
    if slug == "callback":
        assert event == data["inbound_event_id"]
    assert "error" in run_code(slug, node, data, env={})


def test_followup_and_error_recovery_decisions():
    job = {"job_id": str(uuid4()), "due_at": 123}
    assert run_code("follow-up", "Next due job", {"status": "pending", **job})[
        "result"
    ] == [{"json": job}]
    assert run_code("follow-up", "Next due job", {"status": "sent", "next_job": job})[
        "result"
    ] == [{"json": job}]
    for status in ("cancelled", "failed", "sent"):
        assert run_code("follow-up", "Next due job", {"status": status})["result"] == []
    error = run_code("follow-up", "Next due job", {"status": "unknown", **job})["error"]
    context = run_code(
        "error", "Recovery context", {"execution": {"error": {"message": error}}}
    )
    assert context["result"][0]["json"] == {
        "job_id": job["job_id"],
        "reason": "send-unknown",
    }
    assert (
        run_code(
            "error",
            "Recovery context",
            {"execution": {"error": {"message": "unrelated"}}},
        )["result"]
        == []
    )


def test_exports_are_reproducible_and_unbound(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "builder", ROOT / "scripts/build-workflows.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    builder.DEST = tmp_path
    builder.main()
    for path in tmp_path.glob("*.json"):
        assert path.read_bytes() == (ROOT / "workflows" / path.name).read_bytes()
        data = json.loads(path.read_text())
        assert not data["active"]
        assert "pinData" not in data
        assert "errorWorkflow" not in data["settings"]
        names = {node["name"] for node in data["nodes"]}
        for node in data["nodes"]:
            assert "credentials" not in node
        for source, connection in data["connections"].items():
            assert source in names
            assert all(
                target["node"] in names
                for branch in connection["main"]
                for target in branch
            )
