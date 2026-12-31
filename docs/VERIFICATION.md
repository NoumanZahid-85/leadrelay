# Verification

The client handover is being checked against both the source and deployed demo.
Results below distinguish verified behavior from operational limits; this is not
a claim that every possible failure has been eliminated.

## Source checks

- Backend and workflow contracts: 32 checks passed; PostgreSQL-only checks are
  skipped in the SQLite run.
- PostgreSQL: 37 checks passed, including concurrent duplicates, delivery versus
  suppression, migrated schema and rollback recovery.
- A new regression check passes for delayed n8n acknowledgement and bounded batch
  dispatch. The acknowledgement timeout was extended after the live batch check.
- Frontend formatting, TypeScript and production build passed.
- The initial browser run stalled. Verification is being repeated with the
  Playwright-managed Chromium version rather than an independently updated browser.

## Live checks

Verified: dashboard/API HTTPS, capability enforcement, unsigned webhook rejection,
duplicate/conflicting event handling, reply suppression and an idempotent signed
booking callback. The extended scenario batch exposed a timing limit in webhook
acknowledgement; affected scenarios are being rechecked after the bounded timeout fix.

## Boundaries

- External telephone/SMS/CRM providers and real calendar bookings are not connected.
- These checks are not a production load test or a security certification.
- Destructive outage/restart testing is not performed against the running shared
  host during handover. Short-wait recovery remains an explicit operational limit.
- No cloud services are stopped by this verification.
