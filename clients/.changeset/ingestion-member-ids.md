---
'@polar-sh/ingestion': minor
---

`client()` on every strategy now takes a member too. When the customer is a team, pass `external_member_id` with `external_customer_id`, or `member_id` with `customer_id`, and the usage is attributed to that member.

Customers and events are snake_case only, the way the Polar API and `@polar-sh/sdk` take them. `client({ customerId })` and `client({ externalCustomerId })` are gone, and so are the camelCase event keys `ingest()` used to accept with an access token (`customerId`, `externalCustomerId`, `memberId`, `externalMemberId`, `externalId`, `parentId`, `organizationId`). Rename them to `customer_id`, `external_customer_id` and so on. The `IngestionCamelCaseEvent` type is removed.

`client()` now takes the SDK's own `ActorInput`, so the object you pass to `polar.actor()` works here too. It also takes the actor `polar.actor()` returns. This needs `@polar-sh/sdk` 1.4.0 or later, also when you pass an access token. The `IngestionStrategyCustomer` and `IngestionStrategyExternalCustomer` types are removed, use `IngestionCustomer`, or `ActorInput` from the SDK, instead.

The OpenTelemetry span attributes `customerId` and `externalCustomerId` have not changed.
