---
name: polar-typescript-sdk
description: Call the Polar API from server-side TypeScript with the versioned createPolar and createPolarCore clients of @polar-sh/sdk. Use when writing or reviewing SDK calls: client configuration, argument and response conventions, pagination, tree-shakable calls, API error handling, webhook signature validation, usage-event ingestion, or migrating an application from the old Polar TypeScript SDK. Setting up Polar and building checkout, portal or entitlement flows is covered by the Polar skills this one points to.
---

# Polar TypeScript SDK

Use the generated, versioned Polar SDK without inventing methods or parameters.

## What this skill covers

This skill covers the SDK itself: configuring the client and calling it correctly. It does not cover setting up Polar or designing a billing integration.

For everything else, use the Polar skills in [polarsource/agent-toolkit](https://github.com/polarsource/agent-toolkit). Install them with the Polar CLI (`npm install -g @polar-sh/cli`, then `polar agent setup`), or read them in that repository.

| Need | Skill |
| --- | --- |
| A Polar organization, an access token or a first product | `setup-polar` |
| Checkout, Customer Portal and webhook endpoints, and granting access | `polar-integration` |
| Products, prices, benefits and meters in a config file | `polar-config` |
| Testing against the sandbox | `polar-testing` |
| Moving from another billing provider | `polar-migration` |

An agent can create the organization and get an access token without a human, who claims the organization afterwards. `setup-polar` explains how, so do not tell the user these can only be made in the dashboard.

## Inspect the application first

1. Identify the installed `@polar-sh/sdk` version and preserve the API version already selected by the application.
2. Inspect generated service signatures, model interfaces, response types, and endpoint-specific errors before writing calls.
3. Use `createPolar` for the full service client. Use `createPolarCore` with individual service functions when bundle size or tree-shaking matters.
4. Identify whether the access token is scoped to an organization. When the selected token does not imply one, create the client with `createPolar({ ..., organizationId })` or pass `organization_id`, and confirm the required endpoint scopes.
5. Keep client, webhook, and environment configuration in trusted server-side code.

## Migrate from the old SDK

Read [Migration from the `<1.0.0` SDK](references/migration-from-v0.md) before changing an application that imports an unversioned `Polar` class or uses camelCase request and response fields. Do not mix old and new client, field-casing, pagination, error, or webhook conventions.

## Configure and reuse the client

Keep production and sandbox access tokens separate. Never expose an organization access token in browser, mobile, or other public client code. Pass `environment: "sandbox"` while testing; omit it or pass `environment: "production"` in production.

```typescript
import { createPolar } from "@polar-sh/sdk/{{ (ir.versions[-2] | default({})).version }}";

const accessToken = process.env.POLAR_ACCESS_TOKEN;
if (!accessToken) {
  throw new Error("POLAR_ACCESS_TOKEN is required");
}

const polar = createPolar({
  accessToken,
  environment: "sandbox",
});

const customerState = await polar.customers.getStateExternal("usr_123");
```

Create the client once for a long-running server and reuse it. The TypeScript client uses `fetch` and does not expose a connection-closing lifecycle.

For tree-shakable individual functions, create a core client and bind only the operations the application uses:

```typescript
import { createPolarCore } from "@polar-sh/sdk/{{ (ir.versions[-2] | default({})).version }}";
import { getStateExternalCustomers } from "@polar-sh/sdk/{{ (ir.versions[-2] | default({})).version }}/services/customers";

const polarCore = createPolarCore({ accessToken });
const getCustomerState = getStateExternalCustomers(polarCore);
const customerState = await getCustomerState("usr_123");
```

## Follow generated argument and output conventions

- Use camelCase service names and methods such as `benefitGrants`, `getStateExternal`, and `iterList`.
- Keep request, query, and response field names in API-style `snake_case`, such as `external_customer_id`.
- Pass path parameters positionally.
- Pass query parameters as an optional object after path parameters.
- Pass request bodies as a single typed object.
- Treat responses as typed plain JavaScript objects.
- Expect UUID and date-time OpenAPI fields to remain strings.
- Consume paginated `iter*` methods with `for await`; each additional page performs another API request.

```typescript
for await (const customer of polar.customers.iterList({
  sorting: ["email"],
})) {
  console.log(customer.id);
}
```

## Validate webhooks

Validate every delivery with the versioned `webhooks.validateEvent` before parsing or acting on it. Read [Webhook validation](references/webhooks.md) before implementing or modifying a receiver. Which events to subscribe to and how to turn them into access is covered by `polar-integration`.

## Ingest metered usage events

Read [Usage-event ingestion](references/usage-events.md) before implementing metered billing. In particular:

- Match the event name and metadata to the configured meter.
- Associate the event with exactly one `customer_id` or `external_customer_id`.
- Assign every logical event a stable, unique `external_id`.
- Reuse the same `external_id` when retrying so Polar can deduplicate the event.
- Inspect both `inserted` and `duplicates` in the ingestion result.
- Enforce usage limits in the application; ingestion does not reject an action because a customer has exhausted a balance.

## Handle API failures intentionally

Handle generated endpoint-specific errors before broad SDK errors. Import base errors from `@polar-sh/sdk` and version-specific endpoint errors from the selected API version's `errors` namespace.

- `PolarNetworkError`: retry only when the operation is safe or carries a stable deduplication identifier.
- `PolarRateLimitError`: apply bounded backoff and honor `retryAfter` when present.
- `PolarServerError`: retry selected 5xx failures with bounded exponential backoff and jitter.
- `PolarClientError`: do not blindly retry authentication, authorization, validation, or not-found failures.

Never create a new usage-event `external_id` during a retry. For other mutations, use an endpoint-supported idempotency mechanism or application-level reconciliation before retrying.
