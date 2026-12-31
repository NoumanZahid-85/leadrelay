<div align="center">

# LeadRelay

### A missed call should still have a next step.

Capture the enquiry. Send the follow-up. Stop when the customer responds.

**[Try the live demo](https://leadrelay.172-198-142-47.sslip.io)**

</div>

![LeadRelay missed-call follow-up dashboard](docs/assets/leadrelay-preview.png)

## Keep the conversation moving

When a call goes unanswered, someone still needs to follow up. LeadRelay gives
each enquiry a clear path—without continuing to chase a customer who has replied.

| Capture | Follow up | Know when to stop |
| --- | --- | --- |
| Keep the enquiry and its status together. | Send the first response and queue one reminder. | Cancel the reminder after a reply, booking or opt-out. |

## How the service works

```mermaid
flowchart LR
    A["Missed call<br/>or website enquiry"] --> B["Enquiry saved"]
    B --> C["First follow-up"]
    C --> D{"Customer responds?"}
    D -->|"Reply, book or opt out"| E["Follow-up stops"]
    D -->|"No response"| F["One reminder"]
    B -. "Needs staff attention" .-> G["Staff review<br/>No automatic message"]

    classDef entry fill:#ffe4d2,stroke:#eaa47a,color:#29211c
    classDef action fill:#eef2f6,stroke:#b8c4d0,color:#1c2936
    classDef success fill:#e1f3e8,stroke:#80b695,color:#173d28
    classDef decision fill:#fff5dd,stroke:#d6b96f,color:#493b18
    class A entry
    class B,C,F,G action
    class D decision
    class E success
```

The customer-facing flow stays simple: an enquiry is saved, an eligible customer
receives a follow-up, and a response stops further chasing. Enquiries that need
attention are left for staff instead of receiving an automatic message.

## See it for yourself

1. Open the demo and choose **Example** for an instant preview, or **Backend demo**
   for the connected service.
2. Select **Simulate call** to see an enquiry enter the follow-up flow.
3. Select **Reply** and watch the pending reminder change to **Follow-up stopped**.

No account is needed. Example mode works locally in the page; Backend demo uses
the deployed service. A cold start can make the first connected request slower.

## What you can see

- **A clear status:** follow the enquiry from acceptance to follow-up or staff review.
- **Controlled follow-up:** one reminder, cancelled when the customer responds.
- **No duplicate chasing:** repeated demo events reuse the existing enquiry.
- **Visible recovery:** temporary CRM failures can retry; uncertain sends need confirmation.
- **Customer control:** reply, booking, opt-out and staff takeover stop pending work.

## Demo scope

This is a working reference application using **synthetic enquiries, messages,
CRM records and bookings**. It does not call or text real customers or book a real
calendar. Real telephone, messaging and CRM connections—and the business's consent
and availability rules—must be configured before customer use.

The connected service needs its hosting and automation online. When those services
are deliberately paused, live follow-up is unavailable.

<div align="center">

**[Open LeadRelay](https://leadrelay.172-198-142-47.sslip.io)**

[Verification](docs/VERIFICATION.md) · [Operator guide](docs/OPERATIONS.md) · [Credits](docs/CREDITS.md)

</div>
