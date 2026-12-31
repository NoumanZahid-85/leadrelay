"""Generate sanitized n8n templates. No host access, credentials or activation."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "workflows"

VERIFY = r"""
const crypto = require('crypto');
const item = $input.first();
const key = $env.LEADRELAY_N8N_SIGNING_KEY;
if (!key || key.length < 32) throw new Error('LeadRelay signing configuration missing');
let raw;
try { raw = await this.helpers.getBinaryDataBuffer(0, 'data'); }
catch { return [{json: {valid: false}}]; }
const headers = item.json.headers || {};
const stamp = headers['x-leadrelay-timestamp'];
const event = headers['x-leadrelay-event'];
const signature = headers['x-leadrelay-signature'];
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
if (raw.length > 4096 || !/^\d{1,12}$/.test(stamp || '') || !uuid.test(event || '') ||
    Math.abs(Math.floor(Date.now()/1000) - Number(stamp)) > 300 ||
    !/^v1=[0-9a-f]{64}$/.test(signature || '')) return [{json: {valid: false}}];
const message = Buffer.concat([Buffer.from(['v1', 'POST', __PATH__, stamp, event, ''].join('\n')), raw]);
const expected = 'v1=' + crypto.createHmac('sha256', key).update(message).digest('hex');
if (!crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature))) return [{json: {valid: false}}];
let body;
try { body = JSON.parse(raw.toString('utf8')); } catch { return [{json: {valid: false}}]; }
if (!body || Array.isArray(body) || typeof body !== 'object') return [{json: {valid: false}}];
__VALIDATE__
return [{json: {valid: true, ...body, inbound_event_id: event}}];
"""

SIGN = r"""
const crypto = require('crypto');
const input = $input.first().json;
const key = $env.LEADRELAY_INTERNAL_SIGNING_KEY;
const base = ($env.LEADRELAY_API_BASE_URL || '').replace(/\/$/, '');
if (!key || key.length < 32 || !/^https:\/\/[^/?#]+$/.test(base))
  throw new Error('LeadRelay HTTPS API/signing configuration missing');
const path = __PATH__;
const payload = __PAYLOAD__;
const raw = JSON.stringify(payload);
const stamp = String(Math.floor(Date.now()/1000));
const event = __EVENT__;
const message = ['v1', 'POST', path, stamp, event, raw].join('\n');
const signature = 'v1=' + crypto.createHmac('sha256', key).update(message).digest('hex');
return [{json: {url: base + path, raw, job_id: input.job_id,
  headers: {'Content-Type': 'application/json', 'X-LeadRelay-Timestamp': stamp,
  'X-LeadRelay-Event': event, 'X-LeadRelay-Signature': signature}}}];
"""

NEXT = r"""
const result = $input.first().json;
if (result.status === 'unknown') throw new Error('LR_JOB=' + result.job_id + ';CLASS=send-unknown');
if (result.status === 'pending') return [{json: {job_id: result.job_id, due_at: result.due_at}}];
if (result.next_job) return [{json: result.next_job}];
return [];
"""


def node(name, kind, params, version=1, **extra):
    return {
        "id": str(uuid5(NAMESPACE_URL, f"leadrelay/{name}")),
        "name": name,
        "type": f"n8n-nodes-base.{kind}",
        "typeVersion": version,
        "position": [0, 0],
        "parameters": params,
        **extra,
    }


def code(name, source):
    return node(name, "code", {"jsCode": source.strip()}, 2)


def sign(name, path, payload, event="crypto.randomUUID()"):
    source = SIGN.replace("__PATH__", json.dumps(path))
    source = source.replace("__PAYLOAD__", payload).replace("__EVENT__", event)
    return code(name, source)


def http(name):
    return node(
        name,
        "httpRequest",
        {
            "method": "POST",
            "url": "={{ $json.url }}",
            "sendHeaders": True,
            "specifyHeaders": "json",
            "jsonHeaders": "={{ JSON.stringify($json.headers) }}",
            "sendBody": True,
            "contentType": "raw",
            "rawContentType": "application/json",
            "body": "={{ $json.raw }}",
            "options": {
                "timeout": 10000,
                "redirect": {"redirect": {"followRedirects": False}},
            },
        },
        4.2,
        onError="continueErrorOutput",
    )


def condition(name, expression):
    return node(
        name,
        "if",
        {
            "conditions": {
                "options": {
                    "caseSensitive": True,
                    "typeValidation": "strict",
                    "version": 2,
                },
                "conditions": [
                    {
                        "id": "test",
                        "leftValue": expression,
                        "rightValue": True,
                        "operator": {
                            "type": "boolean",
                            "operation": "true",
                            "singleValue": True,
                        },
                    }
                ],
                "combinator": "and",
            },
            "options": {},
        },
        2.2,
    )


def subworkflow():
    return node(
        "Start follow-up",
        "executeWorkflow",
        {
            "source": "database",
            "workflowId": {
                "__rl": True,
                "value": "REPLACE_WITH_FOLLOW_UP_ID",
                "mode": "id",
            },
            "mode": "each",
            "options": {"waitForSubWorkflow": False},
        },
        1.2,
    )


def failure(signer):
    source = r"""
const value = $input.first().json;
const error = value.error || value;
const message = typeof error === 'string' ? error : String(error.message || '') + ' ' + String(error.description || '');
const numeric = Number(error.httpCode || error.statusCode || error.status || error.context?.httpCode);
const match = /\b([45]\d\d)\b/.exec(message);
const status = numeric >= 400 && numeric <= 599 ? numeric : match ? Number(match[1]) : 0;
let category = 'unknown';
if (/json.*(?:valid|parse|format)|unexpected token/i.test(message)) category = 'json-format';
else if (status) category = 'http-' + status;
else if (/timeout|timed out/i.test(message)) category = 'timeout';
else if (/certificate|ssl|tls/i.test(message)) category = 'tls';
else if (/enotfound|econnrefused|network/i.test(message)) category = 'network';
throw new Error('LR_JOB=' + __SIGNED__.job_id + ';CLASS=backend-request;DIAG=' + category);
"""
    return code(
        "Report recoverable failure",
        source.replace("__SIGNED__", "$(" + json.dumps(signer) + ").item.json"),
    )


def write(slug, nodes, edges):
    for index, item in enumerate(nodes):
        item["position"] = [(index % 5) * 280, (index // 5) * 240]
    connections = {}
    for source, target, output in edges:
        branches = connections.setdefault(source, {"main": []})["main"]
        while len(branches) <= output:
            branches.append([])
        branches[output].append({"node": target, "type": "main", "index": 0})
    workflow = {
        "name": f"LeadRelay {slug}",
        "active": False,
        "nodes": nodes,
        "connections": connections,
        "settings": {
            "executionOrder": "v1",
            "timezone": "UTC",
            "saveDataSuccessExecution": "none",
            "saveDataErrorExecution": "none",
            "saveExecutionProgress": False,
            "callerPolicy": "workflowsFromSameOwner",
        },
        "tags": [],
    }
    DEST.mkdir(exist_ok=True)
    (DEST / f"{slug}.json").write_text(
        json.dumps(workflow, indent=2) + "\n", encoding="utf-8"
    )


def webhook_nodes(slug, validate):
    path = "/webhook/leadrelay-" + slug
    verifier = VERIFY.replace("__PATH__", json.dumps(path)).replace(
        "__VALIDATE__", validate
    )
    return [
        node(
            "Signed webhook",
            "webhook",
            {
                "httpMethod": "POST",
                "path": "leadrelay-" + slug,
                "responseMode": "responseNode",
                "options": {"rawBody": True},
            },
            2,
            webhookId=str(uuid5(NAMESPACE_URL, path)),
        ),
        code("Verify raw signature", verifier),
        condition("Valid signature", "={{ $json.valid }}"),
        node(
            "Reject request",
            "respondToWebhook",
            {
                "respondWith": "json",
                "responseBody": '{"detail":"Invalid signed request"}',
                "options": {"responseCode": 401},
            },
            1.4,
        ),
        node(
            "Accept request",
            "respondToWebhook",
            {
                "respondWith": "json",
                "responseBody": '{"accepted":true}',
                "options": {"responseCode": 202},
            },
            1.4,
        ),
    ]


def webhook_edges():
    return [
        ("Signed webhook", "Verify raw signature", 0),
        ("Verify raw signature", "Valid signature", 0),
        ("Valid signature", "Accept request", 0),
        ("Valid signature", "Reject request", 1),
    ]


def main():
    nodes = webhook_nodes(
        "ingest",
        "if (!uuid.test(body.job_id || '') || !uuid.test(body.lead_id || '') || Object.keys(body).some(k => !['job_id','lead_id'].includes(k))) return [{json: {valid:false}}];",
    )
    nodes += [
        sign("Sign route", "/internal/route", "({job_id: input.job_id})"),
        http("Route"),
        condition("Eligible", "={{ $json.route === 'eligible' }}"),
        subworkflow(),
        failure("Sign route"),
    ]
    write(
        "ingest-and-route",
        nodes,
        webhook_edges()
        + [
            ("Accept request", "Sign route", 0),
            ("Sign route", "Route", 0),
            ("Route", "Eligible", 0),
            ("Route", "Report recoverable failure", 1),
            ("Eligible", "Start follow-up", 0),
        ],
    )
    nodes = [
        node(
            "Follow-up input",
            "executeWorkflowTrigger",
            {"inputSource": "passthrough"},
            1.1,
        ),
        code(
            "Validate job",
            "const j = $input.first().json; if (!/^[0-9a-f-]{36}$/i.test(j.job_id || '')) throw new Error('Invalid job'); return [{json:{job_id:j.job_id,due_at:Number(j.due_at || 0)}}];",
        ),
        node(
            "Wait until due",
            "wait",
            {
                "resume": "specificTime",
                "dateTime": "={{ new Date(Math.max(Date.now() + 1000, $json.due_at * 1000)).toISOString() }}",
            },
            1.1,
            webhookId=str(uuid5(NAMESPACE_URL, "leadrelay/wait")),
        ),
        sign("Sign delivery", "/internal/deliver", "({job_id: input.job_id})"),
        http("Deliver"),
        code("Next due job", NEXT),
        failure("Sign delivery"),
    ]
    write(
        "follow-up",
        nodes,
        [
            ("Follow-up input", "Validate job", 0),
            ("Validate job", "Wait until due", 0),
            ("Wait until due", "Sign delivery", 0),
            ("Sign delivery", "Deliver", 0),
            ("Deliver", "Next due job", 0),
            ("Deliver", "Report recoverable failure", 1),
            ("Next due job", "Wait until due", 0),
        ],
    )
    nodes = webhook_nodes(
        "callback",
        "if (!uuid.test(body.lead_id || '') || !['reply','book','opt-out','takeover'].includes(body.action) || Object.keys(body).some(k => !['lead_id','action'].includes(k))) return [{json:{valid:false}}];",
    )
    nodes += [
        sign(
            "Sign callback",
            "/internal/callback",
            "({lead_id: input.lead_id, action: input.action})",
            "input.inbound_event_id",
        ),
        http("Apply callback"),
    ]
    # Callback errors remain visible as failed executions; no unknown job is inferred.
    nodes[-1].pop("onError")
    callback_edges = [edge for edge in webhook_edges() if edge[1] != "Accept request"]
    write(
        "callback",
        nodes,
        callback_edges
        + [
            ("Valid signature", "Sign callback", 0),
            ("Sign callback", "Apply callback", 0),
            ("Apply callback", "Accept request", 0),
        ],
    )
    nodes = [
        node("Execution error", "errorTrigger", {}),
        code(
            "Recovery context",
            r"""
const message = $input.first().json.execution?.error?.message || '';
const match = /LR_JOB=([0-9a-f-]{36});CLASS=(send-unknown|backend-request)/i.exec(message);
if (!match) return []; // No job correlation: use the signed owner recovery command.
return [{json: {job_id:match[1], reason:match[2]}}];
""",
        ),
        sign(
            "Sign reconciliation",
            "/internal/reconcile",
            "({job_id:input.job_id,actor:'n8n-error',reason:input.reason,correlation_id:crypto.randomUUID()})",
        ),
        http("Reconcile"),
        code("Next due job", NEXT),
        subworkflow(),
    ]
    nodes[3].pop(
        "onError"
    )  # A failing error workflow must not recursively retry itself.
    write(
        "error",
        nodes,
        [
            ("Execution error", "Recovery context", 0),
            ("Recovery context", "Sign reconciliation", 0),
            ("Sign reconciliation", "Reconcile", 0),
            ("Reconcile", "Next due job", 0),
            ("Next due job", "Start follow-up", 0),
        ],
    )


if __name__ == "__main__":
    main()
