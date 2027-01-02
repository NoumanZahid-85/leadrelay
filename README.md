# LeadRelay

**Give every missed inquiry a next step.**

When a plumber is on site or an HVAC crew is out on a call, a voicemail or web request can sit unanswered. LeadRelay gives home-service teams and the agencies supporting them one inbox to see who needs a reply, what the customer needs and when a dispatcher should take over.

[**Open the interactive demo**](https://leadrelay.172-198-142-47.sslip.io/) · [See the pilot evidence](#pilot-evidence) · [Run locally](#run-locally)

**Try it in a minute.** Choose a sample business, select **Book a visit** and press **Play**. Watch the reminder disappear when the customer replies. In **Demo studio**, ask to speak to a person, then select **Take over** to respond as the dispatcher.

![Demo inbox showing a plumbing inquiry, customer reply and cancelled reminder](docs/assets/owner-inbox.png)

## From inquiry to handoff

| Situation | What the team sees |
| --- | --- |
| A missed call during a job | A callback opportunity with message permission checked before outreach |
| A web inquiry arrives twice | One lead and one initial job for the same event ID |
| A customer replies or asks for a person | The reminder stops. A dispatcher can review the conversation and take over. |
| A customer sends STOP | The lead is marked opted out and further automated follow-up is suppressed. |

```mermaid
flowchart TD
    A[Signed synthetic inquiry] --> B[FastAPI on Azure]
    B --> C[(Neon PostgreSQL and outbox)]
    C --> D[Event-driven worker]
    D --> E[n8n signed webhook]
    E --> F{API qualification}
    F -->|Eligible| G[HubSpot test contact]
    F -->|Needs review| H[Staff handoff]
    G --> I[Simulated reply and reminder]
    I --> J[Reply or opt-out cancels pending work]
    E -->|Timeout| K[Bounded retry from outbox]
    K --> D
    K -->|Exhausted| H
```

[API health](https://leadrelay.172-198-142-47.sslip.io/pilot/health) ? [n8n editor](https://n8n.172-198-142-47.sslip.io/workflow/kztPwH5D0tBc3v8e) ? [Execution history](https://n8n.172-198-142-47.sslip.io/workflow/kztPwH5D0tBc3v8e/executions) (owner login required)

The public dashboard runs a separate simulation. In staging, n8n calls signed FastAPI routes and the API writes to HubSpot. The worker wakes on new work, scheduled deadlines and startup. It does not poll Neon while idle. WhatsApp is outside this flow.

**Recovery.** The API saves the lead and pending work together. Replaying the same event reuses its receipt. Conflicting data under that ID is rejected. If n8n is unavailable, the worker retries stored jobs. An uncertain send waits for reconciliation to avoid a second message.

**Business boundaries.** The service scopes records and job lookups to the configured business. An agency rollout still needs authenticated staff access and verified tenant configuration for each client.

## Pilot evidence

| Cloud check | Observed result |
| --- | --- |
| Signed intake and replay | Signed replays of the same event returned the original receipt. Neon held one fictional missed-call inquiry. |
| HubSpot | One matching **LeadRelay Pilot** contact. Its identifier matched the Neon record. |
| n8n | Initial delivery calls timed out. The contact persisted and [execution 54](https://n8n.172-198-142-47.sslip.io/workflow/kztPwH5D0tBc3v8e/executions/54) completed the simulated reminder. |
| Suppression | The reminder had already run. Separate controlled reply and opt-out events each cancelled a temporary pending job. After both pilot containers restarted, the same lead remained opted out with no pending jobs. |
| WhatsApp | Disabled. Meta rejected the saved access token (error 190). Live inbound messages, delivery and STOP remain unverified. |

**Earlier local rehearsal.** This screenshot shows the separate run where a reply arrived before the reminder.

![Sanitized local report showing HubSpot confirmation and reminder cancellation](docs/assets/crm.png)

**Before customer use**, connect approved intake sources, confirm sender eligibility and billing, configure consent and message templates, verify end-to-end delivery, and assign staff to monitor exceptions.

## Run locally

The dashboard uses React, TypeScript and Vite. FastAPI and SQLAlchemy use SQLite for local demos and Neon PostgreSQL for the [cloud pilot](staging/cloud.yaml).

On Windows with Python 3.13, uv and Node.js 26, run these commands from a fresh checkout in separate PowerShell windows.

```powershell
./scripts/dev.ps1
```

```powershell
./scripts/dashboard.ps1 -Install
```

Open the [local inbox](http://127.0.0.1:5173/). The default setup uses mock providers. See the [n8n workflow](staging/ingest.json), [cloud deployment](staging/cloud.yaml) and [dashboard credits](docs/CREDITS.md).
