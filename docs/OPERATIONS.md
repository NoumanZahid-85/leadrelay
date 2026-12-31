# Operations

## Resource inventory

| Resource | Current deployment | Role |
| --- | --- | --- |
| API | `leadrelay-api`, `rg-leadrelay-austriaeast`, Austria East | Azure Container Apps; 0.25 vCPU, 0.5 GiB, Consumption, 0–1 replicas |
| API environment | `cae-leadrelay-aue` | Consumption-only environment; no paid logging workspace |
| Shared host | `vm-shared-n8n-isc`, `rg-terraform-dev`, India South Central | Ubuntu VM, Standard_B2ats_v2; n8n, external runner and Caddy/static dashboard |
| Workflow database | `pg-shared-n8n-isc`, India South Central | Azure PostgreSQL Flexible Server, Standard_B1ms, 32 GiB; n8n state only |
| Application database | Separate Neon PostgreSQL database | LeadRelay receipts, leads, consent fixtures, jobs, audit and mock effects |
| Host storage/network | 32 GiB OS disk, static public IPv4, VNet, subnet, NIC and NSG | Persistent host and controlled access |
| Image/source | GHCR and GitHub | Immutable production image, source and image-publishing workflow |
| Cost monitoring | Azure subscription budget alert | Notification only; an alert does not stop spending |

The VM and workflow database are shared infrastructure. Confirm no other workflow
depends on them before any shutdown. Neon is independent of the n8n database.

## Should the host stay on?

For a portfolio presentation, starting the services only when needed is reasonable.
For a client expecting unattended missed-call handling, keep the automation and its
database available: an offline n8n instance cannot receive webhooks or run reminders.

In this deployment the dashboard also lives on the VM. Deallocating that VM takes
both the website and automation offline. Merely stopping the n8n Docker container
does not stop Azure VM compute billing.

## Safe manual pause/resume

These commands are operator instructions, not scheduled jobs. They have not been
executed as part of the handover checks. Use an authenticated Azure CLI account
with access to the named resources; verify names before running commands.

Before pausing, close the demo window, finish or suppress pending leads and retain
backups. Consider disabling demo writes through the deployment configuration while
automation is offline. Do not pause during a client service window.

```powershell
# Pause: release VM compute, then stop the separate n8n database compute.
az vm deallocate --resource-group rg-terraform-dev --name vm-shared-n8n-isc
az postgres flexible-server stop --resource-group rg-terraform-dev --name pg-shared-n8n-isc

# Resume: start the database first and wait for Ready, then start the VM.
az postgres flexible-server start --resource-group rg-terraform-dev --name pg-shared-n8n-isc
az postgres flexible-server show --resource-group rg-terraform-dev --name pg-shared-n8n-isc --query state --output tsv
az vm start --resource-group rg-terraform-dev --name vm-shared-n8n-isc
```

After resuming, confirm n8n readiness, dashboard HTTPS and API `/health`. Restore
demo writes if disabled. Review pending outbox work and use signed owner recovery
where needed. Short Wait executions are not a substitute for durable recovery.

### Charges that remain

- VM **deallocation** stops VM compute charges; a guest OS shutdown or allocated
  Stopped state does not. Disk and networking resources can still incur charges.
  [Azure VM states and billing](https://learn.microsoft.com/azure/virtual-machines/states-billing)
- A stopped PostgreSQL Flexible Server automatically starts after seven days.
  Storage and applicable backup charges remain; stopping is not a permanent
  suspension. [PostgreSQL stop behavior](https://learn.microsoft.com/azure/postgresql/configure-maintain/how-to-stop-server)
- The Consumption API has a zero-replica minimum and can scale to zero without
  resource-consumption charges at zero. Requests can wake it again; do not add
  artificial keep-alive traffic. [Container Apps scaling](https://learn.microsoft.com/azure/container-apps/scale-app)
- These controls do not guarantee a zero bill. Check actual usage, retained
  storage, static IP charges and the subscription's remaining allowances.

## Configuration and releases

Use `backend/.env.example` and `dashboard/.env.example`. The production API needs
a direct PostgreSQL TLS URL, two distinct signing keys, the n8n HTTPS ingest URL,
the frontend origin and mock provider modes. Credentials belong in private
environment storage and Container Apps secrets, never in the frontend or Git.

The workflow exports are templates. Import follow-up first; bind its workflow ID
in ingest and error; select the error workflow in the other three workflows.
Configure these values privately for Code-node signing:

| n8n value | Corresponding application setting |
| --- | --- |
| `LEADRELAY_API_BASE_URL` | Public HTTPS API origin |
| `LEADRELAY_N8N_SIGNING_KEY` | `N8N_SIGNING_KEY` |
| `LEADRELAY_INTERNAL_SIGNING_KEY` | `INTERNAL_SIGNING_KEY` |

Keep editing restricted to a trusted owner. The external runner must permit the
standard `crypto` module. Environment access is not an isolation boundary from
other process environment values. Do not publish execution samples or credentials.

The image workflow publishes a commit-tagged image. Deploy by immutable digest
after reviewing Terraform. Adapt registry namespace and deployment values for a
client environment. Automatic scoped OIDC deployment is not configured in this
release; image publication alone does not roll out future infrastructure changes.

For the frontend, set `NEXT_PUBLIC_API_URL` to the HTTPS API origin before
`npm run build`; publish `dashboard/dist`. The current hosting needs no custom domain.

One known Terraform follow-up is a service-normalized/default-field diff confined
to the Container App. Reconcile ingress/scale defaults before the next rollout;
do not apply an unreviewed plan or hide all infrastructure changes with broad ignores.

## Recovery and backup

An accepted event remains in the durable application outbox. When n8n is unavailable,
work can remain pending. A later accepted event or signed owner recovery dispatches
up to three overdue jobs after their dispatch lease is eligible; there is no
background recovery scheduler.

```powershell
backend/.venv/Scripts/python.exe scripts/recover.py --job <job-uuid> --api <https-api-origin>
```

This command reads the local signing key privately, reconciles unknown mock sends
and requests bounded recovery. Never blindly resend an uncertain real-provider
request. Preserve the Neon database, n8n database, n8n encryption key, host volume
and private environment settings in the operator's backup process. Do not place
backup credentials or database dumps in the repository.
