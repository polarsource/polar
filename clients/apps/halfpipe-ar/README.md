# Halfpipe AR

Halfpipe is a local accounts receivable demo for the [Polar Platform API](https://polar.sh/docs/integrate/platform/overview).
Each merchant has a Polar organization. Halfpipe owns contracts, prices, billing
periods and invoices. Polar stores customers, meters and usage events.

## Run locally

Use Node.js 24 or newer and a recent Polar CLI with `polar auth identity-token`
on your PATH. The demo defaults to the sandbox.

1. Run `polar auth login --sandbox` and `polar auth identity --sandbox`.
2. Ask the Polar team to configure a sandbox platform federation policy with
   the issuer, audience and subject from that command. Grant `organizations:write`,
   `customers:write`, `meters:write` and `events:write`.
3. Put `POLAR_PLATFORM_ID=<your sandbox platform UUID>` in
   `clients/apps/halfpipe-ar/.env.local`.
4. Run `pnpm install` from `clients/`, then `pnpm dev` from this directory.
   Open [Halfpipe](http://127.0.0.1:3002).

For a local API, use a current Polar backend with platform and CLI identity
support. Set `POLAR_BASE_URL=http://127.0.0.1:8000`, use `--local` for both
CLI commands and configure the local platform ID and federation policy.

The demo assumes one trusted operator. Anyone who can reach it can manage
every organization on the configured platform. Keep it on localhost.

## Try two organizations

1. Create Northstar or select an existing organization. Halfpipe assigns each
   new merchant a unique external ID.
2. Create a schedule starting two months ago. Halfpipe provisions the default
   meters and creates a customer in that organization.
3. Backfill usage, grant credits and run billing. Halfpipe prices the quantities
   from Polar and freezes them on each invoice.
4. Choose **Switch organization** in the sidebar and create a second merchant.
   Open both in separate tabs and compare their API logs.

Live usage buttons and the simulator use `sdk.track()`. Each server process
reuses one SDK client and in-memory queue per organization. Actions flush
the queue before refreshing. The API log shows the batches Polar accepted,
which can include events from several actions, and flags delivery failures.
Historical backfills use `sdk.events.ingest()` in batches of up to 500 events.

The simulator groups ten seconds of traffic per refresh. Halfpipe caches meter
IDs per organization and reuses closed-period previews for up to a minute.
Backfills clear those previews. Billing always reads fresh usage from Polar.

On a 429, direct API calls share a cooldown across organizations in the same
server process and retry up to twice, honoring `Retry-After`. The SDK queue
handles retries for live events.

The SDK exchanges a CLI identity token for a short-lived platform token using
Workload Identity Federation. The platform client lists and creates organizations.

Halfpipe links to merchants by `/external-<external-id>`. It verifies access with
`organizations.getExternal()` and scopes the SDK client with
`organizationExternalId`. Expand a log entry to see
`Polar-Organization: external/<external-id>`. The cURL examples use
`$POLAR_ACCESS_TOKEN` as a placeholder for a temporary platform token.

Existing Polar UUID links still work. Halfpipe also uses UUID links when an
organization has no external ID or it cannot be used as a single URL segment.
Both routes share the same SDK client, queue and local file.

**Reset this organization** clears only its local state in
`.data/<organization-id>.json`. Polar keeps its customers, meters and events.
The previous single-organization file `.data/halfpipe.json` stays untouched.
