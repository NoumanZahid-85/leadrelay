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
    A[Incoming inquiry] --> B{Qualified and permitted?}
    B -->|Needs review| H[Human handoff]
    B -->|Yes| C[FastAPI and PostgreSQL]
    C --> D[Outbox worker]
    D --> E[n8n workflow]
    E --> F[CRM update]
    F --> G[WhatsApp reply]
    G --> I{Customer response}
    I -->|No reply| J[Eligible follow-up]
    I -->|Reply or STOP| K[Cancel reminder]
    I -->|Requests help| H
    E -->|Unavailable| R[Retry from durable outbox]
    R --> D
    R -->|Attempts exhausted| H
    G -->|Outcome uncertain| L[Check provider status]
    L -->|Unresolved| H
```

The diagram shows the intended customer journey. The CRM workflow and WhatsApp adapter are tested separately. The public demo uses fictional conversations and simulated bookings.

**Recovery.** The API saves the lead and pending work together. Replaying the same event reuses its receipt. Conflicting data under that ID is rejected. If n8n is unavailable, the worker retries stored jobs. An uncertain send waits for reconciliation to avoid a second message.

**Business boundaries.** The service scopes records and job lookups to the configured business. An agency rollout still needs authenticated staff access and verified tenant configuration for each client.

## Pilot evidence

![Sanitized staging report showing HubSpot confirmation and cancellation after a simulated reply](docs/assets/crm.png)

| Check | Observed result |
| --- | --- |
| HubSpot test account | One fictional inquiry qualified and a contact was confirmed. The simulated response took 4 seconds. The simulated reply cancelled the reminder. |
| Local PostgreSQL and n8n rehearsal | Three receipts, two mock CRM records, two simulated messages and zero pending jobs. The expired case went to review. |
| Focused automated checks | 22 passed across staging, HubSpot and WhatsApp, including duplicate callbacks, STOP and uncertain sends. Provider calls were mocked. |
| WhatsApp | Private webhook verification passed. An unsigned request returned HTTP 401. Live delivery remains unverified. |

**Before customer use**, connect approved intake sources, confirm sender eligibility and billing, configure consent and message templates, verify end-to-end delivery, and assign staff to monitor exceptions.

## Run locally

The dashboard uses React, TypeScript and Vite. FastAPI and SQLAlchemy use SQLite for local demos and PostgreSQL in the Docker staging setup.

On Windows with Python 3.13, uv and Node.js 26, run these commands from a fresh checkout in separate PowerShell windows.

```powershell
./scripts/dev.ps1
```

```powershell
./scripts/dashboard.ps1 -Install
```

Open the [local inbox](http://127.0.0.1:5173/). The default setup uses mock providers. See the [n8n workflow](staging/ingest.json), [staging configuration](staging/compose.yaml) and [dashboard credits](docs/CREDITS.md).
