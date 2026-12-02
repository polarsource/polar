---
name: polar-python-sdk
description: Call the Polar API from server-side Python with the versioned Polar and PolarAsync clients. Use when writing or reviewing SDK calls: client configuration, argument and response conventions, pagination, API error handling, webhook signature validation, usage-event ingestion, or migrating an application from the old Polar Python SDK. Setting up Polar and building checkout, portal or entitlement flows is covered by the Polar skills this one points to.
---

# Polar Python SDK

Use the generated, versioned Polar SDK without inventing methods or parameters.

## What this skill covers

This skill covers the SDK itself: configuring the client and calling it correctly. It does not cover setting up Polar or designing a billing integration.

For everything else, use the Polar skills in [polarsource/agent-toolkit](https://github.com/polarsource/agent-toolkit). Install them with the Polar CLI (`curl -fsSL https://polar.sh/install.sh | bash`, then `polar agent setup`), or read them in that repository.

| Need | Skill |
| --- | --- |
| A Polar organization, an access token or a first product | `setup-polar` |
| Checkout, Customer Portal and webhook endpoints, and granting access | `polar-integration` |
| Products, prices, benefits and meters in a config file | `polar-config` |
| Testing against the sandbox | `polar-testing` |
| Moving from another billing provider | `polar-migration` |

An agent can create the organization and get an access token without a human, who claims the organization afterwards. `setup-polar` explains how, so do not tell the user these can only be made in the dashboard.

## Inspect the application first

1. Identify the installed `polar-sdk` version and preserve the API version already selected by the application.
2. Inspect generated service signatures, input `TypedDict` definitions, output dataclasses, and endpoint-specific errors before writing calls.
3. Use `Polar` in synchronous code and `PolarAsync` in asynchronous code. Do not mix blocking SDK calls into an async request path.
4. Identify whether the access token is scoped to an organization. When the selected token does not imply one, create the client with `Polar(..., organization_id=...)` or pass `organization_id`, and confirm the required endpoint scopes.
5. Keep client, webhook, and environment configuration on the server.

## Migrate from the old SDK

Read [Migration from the `<1.0.0` SDK](references/migration-from-v0.md) before changing an application that imports `polar_sdk`, calls `_async` operation variants, or paginates with `.next()`. Do not mix old and new client, model, pagination, error, or webhook conventions.

## Configure and reuse the client

Keep production and sandbox access tokens separate. Never expose an organization access token in browser, mobile, or other public client code. Pass `environment="sandbox"` while testing; omit it or pass `environment="production"` in production.

```python
import os

from polar.v{{ (ir.versions[-2] | default({})).version | replace("-", "_") | replace(".", "_") }} import Polar

with Polar(
    os.environ["POLAR_ACCESS_TOKEN"],
    environment="sandbox",
) as polar:
    customer_state = polar.customers.get_state_external("usr_123")
```

For a long-running service, create one client during application startup, reuse its connection pool, and close it during application shutdown. Do not create a new client for every incoming request.

Use the async client with an application-lifetime async context in async services:

```python
import os

from polar.v{{ (ir.versions[-2] | default({})).version | replace("-", "_") | replace(".", "_") }} import PolarAsync


async def load_customer_state() -> None:
    async with PolarAsync(os.environ["POLAR_ACCESS_TOKEN"]) as polar:
        customer_state = await polar.customers.get_state_external("usr_123")
        print(customer_state)
```

## Follow generated argument and output conventions

- Pass path parameters positionally.
- Pass query and request-body parameters as keyword arguments.
- Treat request payload definitions as generated `TypedDict` schemas.
- Treat JSON object responses as generated, slotted dataclass instances or unions.
- Expect UUID and date-time OpenAPI fields to remain strings in this SDK version.
- Use `iter_*` for paginated endpoints. Use `for` with `Polar` and `async for` with `PolarAsync`; each additional page performs another API request.

## Validate webhooks

Validate every delivery with the versioned `validate_event` before parsing or acting on it. Read [Webhook validation](references/webhooks.md) before implementing or modifying a receiver. Which events to subscribe to and how to turn them into access is covered by `polar-integration`.

## Ingest metered usage events

Read [Usage-event ingestion](references/usage-events.md) before implementing metered billing. In particular:

- Match the event name and metadata to the configured meter.
- Associate the event with exactly one `customer_id` or `external_customer_id`.
- Assign every logical event a stable, unique `external_id`.
- Reuse the same `external_id` when retrying so Polar can deduplicate the event.
- Inspect both `inserted` and `duplicates` in the ingestion result.
- Enforce usage limits in the application; ingestion does not reject an action because a customer has exhausted a balance.

## Handle API failures intentionally

Handle generated endpoint-specific errors before broad SDK errors. Classify common base errors as follows:

- `PolarNetworkError`: retry only when the operation is safe or carries a stable deduplication identifier.
- `PolarRateLimitError`: apply bounded backoff and honor `retry_after` when present.
- `PolarServerError`: retry selected 5xx failures with bounded exponential backoff and jitter.
- `PolarClientError`: do not blindly retry authentication, authorization, validation, or not-found failures.

Never create a new usage-event `external_id` during a retry. For other mutations, use an endpoint-supported idempotency mechanism or application-level reconciliation before retrying.
