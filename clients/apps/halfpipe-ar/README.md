# Halfpipe AR

A prototype of a partner integration: **Halfpipe** (a stand-in for a spend
platform with an accounts-receivable product) uses Polar purely as a metering
backend for its customers. You're logged in as Tony Stock, who runs the
"Ramp - Northstar" business and bills his own clients through Halfpipe.

The split:

| Halfpipe owns                         | Polar owns                     |
| ------------------------------------- | ------------------------------ |
| Contracts and billing schedules       | Meters (what to count)         |
| Prices and the period boundaries      | Customers (who usage is for)   |
| Invoices, with frozen quantities      | Raw events and quantities      |

There are no subscriptions or products in Polar. At billing time Halfpipe asks
`GET /v1/meters/{id}/quantities` for the closed period, prices the result itself
and freezes it on an invoice.

## Run it

1. Start the Polar stack locally (API on `http://127.0.0.1:8000`).
2. Create an **organization access token** for organization
   `18788976-eaf1-459d-a0b5-b453dc4a9dfd` with the organizations (read), customers, events and
   meters scopes.
3. `cp .env.example .env.local` and paste the token.
4. `pnpm install` from `clients/`, then `pnpm dev` here. It runs on
   http://localhost:3002.

Halfpipe's own state lives in `.data/halfpipe.json`. "Reset demo" clears it but
leaves the Polar customers, meters and events in place.

## Demo script

1. **New schedule**: create a contract that started two months ago. Halfpipe
   provisions two meters (`halfpipe_api_calls`, `halfpipe_compute_minutes`) on
   first use and creates a Polar customer with Halfpipe's external ID.
2. **Backfill since start**: ingests randomly spread, backdated events for every
   period so far. Use the `+100 API calls` buttons for live usage.
3. **Run billing**: invoices each closed period from Polar's quantities.
