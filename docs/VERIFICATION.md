# Verification

Verified against the source and deployed demo on 31 December 2026. Results below
describe the checks completed and their limits.

## Source checks

- PostgreSQL: 38 checks passed, including backend and workflow contracts,
  concurrent duplicates, delivery versus
  suppression, migrated schema and rollback recovery.
- Delayed n8n acknowledgement and bounded batch dispatch have regression coverage.
- Frontend formatting, TypeScript and production build passed.
- Browser verification is incomplete: the current run encountered timeouts,
  including mobile interaction and accessibility scenarios. Several responsive
  widths passed, but a clean 70-check browser result is not confirmed.

## Live checks

**17 live checks passed across eight synthetic sessions**, with no failed checks:

- Dashboard/API HTTPS, capability enforcement and unsigned webhook rejection.
- Duplicate/conflicting event handling without disclosing session capabilities.
- Reply suppression, including after the reminder due time.
- Idempotent signed booking callback and cancellation of pending work.
- No-consent and permanent CRM failure paths without an automatic send.
- Transient and rate-limited CRM recovery bounded to three attempts.
- Uncertain-send reconciliation without retry, and opt-out suppression.
- Exactly one initial message and one due reminder for an eligible enquiry.

## Boundaries

- External telephone/SMS/CRM providers and real calendar bookings are not connected.
- These checks are not a production load test or a security certification.
- Destructive outage/restart testing is not performed against the running shared
  host during handover. Short-wait recovery remains an explicit operational limit.
- No cloud services are stopped by this verification.
