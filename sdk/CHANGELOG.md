# Changelog

All notable changes to the Polar SDKs will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Entries apply to all SDKs unless prefixed with a language name, such as `Python:` or `TypeScript:`.
History up to [1.0.0-alpha.22] is available in the existing GitHub releases.

## [Unreleased]

## [1.9.0] - 2026-12-18

### Added

- 2027-01: manage platform webhook endpoints, rotate signing secrets, list deliveries and replay events with `platformWebhooks` (`platform_webhooks` in Python).
- 2027-01: webhook payloads include `organization_id` and nullable `external_organization_id` to identify the organization that triggered the event.
- 2027-01: get products and benefits by external ID with `products.getExternal` and `benefits.getExternal` (`get_external` in Python).
- 2027-01: pass `billing_name` when creating or updating a customer.
- 2027-01: customer portal products and subscription products include `external_id`.

## [1.8.0] - 2026-12-17

### Added

- 2027-01: get and update organizations by external ID with `organizations.getExternal` and `organizations.updateExternal` (`get_external` and `update_external` in Python). Pass one or more external IDs to `organizations.list` with `external_id`.
- With a platform token, pass `organizationExternalId` in TypeScript or `organization_external_id` in Python to scope a client to an organization by its external ID.

### Changed

- Clients that reuse the same workload identity now share a cached access token per API base URL.

### Fixed

- The Polar CLI identity provider now uses `--local` for `http://127.0.0.1:8000`.

## [1.7.0] - 2026-12-16

### Added

- Workload identity federation. Pass `workloadIdentity(...)` as `accessToken` in TypeScript or `WorkloadIdentity(...)` to `Polar` or `PolarAsync` in Python. The client exchanges an OIDC token for a short-lived Polar access token, caches it and refreshes it on demand. Providers include GitHub Actions, AWS, Google Cloud and Vercel.

### Changed

- 2027-01 regeneration.

## [1.6.0] - 2026-12-07

### Added

- TypeScript: with a `config`, `track` and `events.ingest` run each event's metadata through its schema in the config before sending it, and throw `InvalidEventError` with the schema's issues when the metadata doesn't match.
- TypeScript: `ExternalId<typeof config, "products">` types an external ID declared in a config.
- Outpost reduces meters that use the unique aggregation, and reads them as their number of distinct values. 1.5.0 listed this but didn't include it.
- 2027-01: disputes include `evidence_requirements`, the evidence to provide when countering the dispute based on its `reason`.

## [1.5.0] - 2026-12-04

### Added

- TypeScript: `createPolar` accepts a `config` option, the `defineConfig` from `@polar-sh/config`. Requests then accept only the config's keys where they take an external ID, and its custom fields' answers, and `track` accepts only the events it declares, with the metadata each event's schema takes. Type a client with `Polar<typeof config>`.
- 2027-01: `meter` and `actor.meter` accept `external_meter_id` instead of `meter_id`, and read the meter version the customer is billed on.
- Outpost supports meters that use the unique aggregation.
- 2027-01: `organizationDomains.delete` (`organization_domains.delete` in Python) throws `OrganizationDomainRequiredBySSO` (409) when the domain is the last verified domain of an organization that enforces SSO.
- 2027-01: card payment metadata includes `wallet`, the digital wallet the card was paid through, such as `apple_pay` or `google_pay`.
- 2027-01: `_llm` event metadata accepts `uncached_input_tokens`, `cache_read_input_tokens`, `cache_write_input_tokens`, `cache_write_1h_input_tokens` and `reasoning_output_tokens`.
- 2027-01: meter credit events can have the `meter_version_change` reason, and include `subscription_id`, `from_meter_id` and `catalog_migration_id`. Meter reset events include `to_meter_id`.

### Changed

- Breaking: `meter` and `actor.meter` take the meter as a named field instead of a positional argument. In TypeScript, `polar.meter(meterId, { customer_id })` becomes `polar.meter({ meter_id, customer_id })` and `actor.meter(meterId)` becomes `actor.meter({ meter_id })`. In Python, pass `meter_id=` as a keyword argument.

### Deprecated

- 2027-01: `cached_input_tokens` in `_llm` event metadata. Use `cache_read_input_tokens` instead.

## [1.4.0] - 2026-12-02

### Added

- `dispute.created` and `dispute.updated` webhooks.
- `catalogs:read` and `catalogs:write` scopes.
- OAuth2 clients accept `id_token_signed_response_alg` (`RS256` or `ES256`) to choose how ID tokens are signed.
- 2027-01: `organizations.listEmbedHosts`, `organizations.addEmbedHosts` and `organizations.removeEmbedHost` manage the hosts allowed to embed an organization's checkout.
- 2027-01: `organizationDomains` (`organization_domains` in Python) lists, creates, verifies and deletes an organization's domains. Verifying a domain adds it and its subdomains to the embed hosts. Errors: `OrganizationDomainAlreadyExists`, `OrganizationDomainVerificationFailed` and `OrganizationDomainVerifiedElsewhere`.
- 2027-01: customer state (`customers.getState`, `customers.getStateExternal` and the `customer.state_changed` webhook) includes the external ID next to each Polar ID: `external_product_id` on `active_subscriptions`, `external_benefit_id` on `granted_benefits` and `external_meter_id` on `active_meters`. Each is `null` when the product, benefit or meter has no external ID.
- 2027-01: `orders.create` references the customer by `customer_id` or `external_customer_id`, and the product by `product_id` or `external_product_id`. It also accepts `currency`, `amount`, `units` and `description`, and throws `OffSessionChargesNotEnabled` (403).
- 2027-01: `subscriptions.create` accepts `external_customer_id` together with `external_product_id`.
- 2027-01: `checkouts.update` accepts `external_product_id` to switch the checkout's product by external ID.
- 2027-01: `subscriptions.update` accepts `external_product_id` to change the subscription's product by external ID.
- 2027-01: `license_keys.validate` and `customer_portal.license_keys.validate` accept `external_benefit_id` and `external_customer_id`.
- 2027-01: `customer_portal.orders.list` accepts a `status` filter.
- 2027-01: `customer_portal.orders.pay` accepts a Stripe shared payment token (`shared_payment_token_id`).
- 2027-01: `products.list` accepts a `meter_id` filter.
- 2027-01: orders include `tax_id` and `tax_behavior`. Customer portal orders include `tax_behavior`.
- 2027-01: public checkouts include `ucp` (Universal Commerce Protocol metadata), and their organization includes `payment_ready` and `payment_unavailable_reason`.
- Python: ASGI and FastAPI integrations. `PolarMiddleware` opens a shared client at startup and drains its event queue before closing it at shutdown, and `PolarDependency` injects the client into FastAPI endpoints. Install the `asgi` or `fastapi` extra.

### Changed

- The bundled agent skills (`polar-typescript-sdk` and `polar-python-sdk`) cover the SDK only: client setup, calling conventions, webhook validation, usage-event ingestion, error handling and migrating from the old SDK. For setting up Polar and building checkout, portal or entitlement flows they point to the Polar skills in [polarsource/agent-toolkit](https://github.com/polarsource/agent-toolkit).
- 2027-01: `currency` on `subscriptions.create` is no longer nullable. Leave it out instead of sending `null`.
- 2027-01: `activation_id`, `benefit_id`, `customer_id` and `increment_usage` on `license_keys.validate` and `customer_portal.license_keys.validate` are no longer nullable. Leave them out instead of sending `null`.

### Removed

- 2027-01: `embed_hosts` on organizations, in the read and update schemas. Use the embed hosts methods on `organizations` instead.
- 2027-01: reactivating a subscription whose trial ended through `customer_portal.subscriptions.update`, with its `NotTrialEndedSubscription` and `MissingBillingDetails` errors.
- 2027-01: `external_id` on discounts, in the create, update and read schemas and the `discounts.list` filter.
- 2027-01: `webhooks.getExternalWebhookEndpoint` and its `AmbiguousExternalWebhookEndpointID` error.
- 2027-01: the `staged_events_ingest_enabled` and `lemon_squeezy_migration_enabled` organization feature settings.

### Fixed

- Outpost no longer reduces meters whose aggregation it doesn't support, such as unique values. It treats them as unknown meters.
- The Redis event queue recovers when Redis drops a connection while the instance sleeps or is delivering events: an event queued on the closed connection is retried once, and a flusher frees its slot once Redis is back.
- Python: an event Redis may have queued before an enqueue failed is still drained.

## [1.3.3] - 2026-11-23

### Fixed

- TypeScript: Fix browser bundler errors (esbuild `--platform=browser`, Convex) caused by buffered metering importing `node:timers/promises`.

## [1.3.2] - 2026-11-20

- Regenerate 2027-01 version. Update schemas won't accept `null` values if the schema type is not nullable.

## [1.3.1] - 2026-11-18

### Fixed

- Fix outpost related bundler errors

## [1.3.0] - 2026-11-16

### Changed

- Python: use HTTPX2 for HTTP transport and its default TLS verification for SDK-created clients. Custom timeouts support both HTTPX and HTTPX2. Pass an `httpx2.AsyncClient` when supplying a client to Outpost or Vercel warmup.

## [1.2.0] - 2026-11-13

- Regenerate 2027-01 version.
- Python: don't break deserialization on unknown enum values.

## [1.1.0] - 2026-11-09

### Added

- Send a `User-Agent` header with the SDK language and version, such as `polar-sdk-python/1.0.3` or `polar-sdk-typescript/1.0.3`.

### Changed

- Rename the metering helper, actor, and strategy event method from `ingest()` to `track()` in both SDKs. The HTTP API remains `polar.events.ingest()`.

### Fixed

- Return `undefined` (`None` in Python) instead of throwing on empty-body success responses, such as the `202` returned by order receipt endpoints while the receipt is being generated.
- TypeScript: export `ClientBase` from each API version entry point, so wrapping `createPolarCore()` in an exported function compiles when emitting declarations.

## [1.0.2] - 2026-10-02

### Changed

- 2027-01 (preview): breaking change to seat-based prices, which now use the shared `tiers` contract instead of `seat_tiers` and `price_per_seat`. Seat quantity bounds use `minimum_units` and `maximum_units` instead of `minimum_seats` and `maximum_seats`.

### Fixed

- TypeScript: expose the HTTP `statusCode` on `PolarServerError` so server errors can be distinguished from network failures.

## [1.0.1] - 2026-09-30

### Added

- Add an `organizationId` option (`organization_id` in Python) to send the `Polar-Organization` header, so a client acts on a single organization when used with a user access token.
- 2027-01: license keys include `subscription_id`, `subscription`, `order_id` and `order`.

### Fixed

- 2026-10: `member_id` and `member` on license keys are typed as always present (`null` when unset), matching what the API returns.

## [1.0.0] - 2026-09-28

### Changed

- Regenerate 2026-04 and 2026-10. They are now frozen.

### Added

- Generate next 2027-01 version.

[Unreleased]: https://github.com/polarsource/polar/compare/sdk%2F1.9.0...HEAD
[1.9.0]: https://github.com/polarsource/polar/compare/sdk%2F1.8.0...sdk%2F1.9.0
[1.8.0]: https://github.com/polarsource/polar/compare/sdk%2F1.7.0...sdk%2F1.8.0
[1.7.0]: https://github.com/polarsource/polar/compare/sdk%2F1.6.0...sdk%2F1.7.0
[1.6.0]: https://github.com/polarsource/polar/compare/sdk%2F1.5.0...sdk%2F1.6.0
[1.5.0]: https://github.com/polarsource/polar/compare/sdk%2F1.4.0...sdk%2F1.5.0
[1.4.0]: https://github.com/polarsource/polar/compare/sdk%2F1.3.3...sdk%2F1.4.0
[1.3.3]: https://github.com/polarsource/polar/compare/sdk%2F1.3.2...sdk%2F1.3.3
[1.3.2]: https://github.com/polarsource/polar/compare/sdk%2F1.3.1...sdk%2F1.3.2
[1.3.1]: https://github.com/polarsource/polar/compare/sdk%2F1.3.0...sdk%2F1.3.1
[1.3.0]: https://github.com/polarsource/polar/compare/sdk%2F1.2.0...sdk%2F1.3.0
[1.2.0]: https://github.com/polarsource/polar/compare/sdk%2F1.1.0...sdk%2F1.2.0
[1.1.0]: https://github.com/polarsource/polar/compare/sdk%2F1.0.2...sdk%2F1.1.0
[1.0.2]: https://github.com/polarsource/polar/compare/sdk%2F1.0.1...sdk%2F1.0.2
[1.0.1]: https://github.com/polarsource/polar/compare/sdk%2F1.0.0...sdk%2F1.0.1
[1.0.0]: https://github.com/polarsource/polar/compare/sdk%2F1.0.0-alpha.22...sdk%2F1.0.0
[1.0.0-alpha.22]: https://github.com/polarsource/polar/releases/tag/sdk%2F1.0.0-alpha.22
