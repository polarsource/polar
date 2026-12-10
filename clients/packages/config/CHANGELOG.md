# @polar-sh/config

## 1.0.1

### Patch Changes

- 0da8960: The error for an unknown meter, benefit or custom field key now carries the key and the declared ones (`reference` and `known`), so the Polar CLI can point at it and suggest the closest match.

## 1.0.0

### Major Changes

- 6e6d4fe: First stable release. The package is now `1.0.0`, with no changes to its API since `0.0.4`.

### Minor Changes

- 48c9c73: Benefits can be license keys, with `licenseKey('License key').prefix('ACME').activations(3)`. Chain `.expires(1, 'year')` and `.usageLimit(100)` to set an expiry and a usage limit. `generateConfig` writes existing license key benefits with `licenseKey()`.

### Patch Changes

- a9bcdd8: `event()` only accepts schemas whose input and output are both objects. A schema that transforms another type into an object, like `z.string().transform(...)`, is now a type error, because Polar stores event metadata as an object.
- 7c255ee: A config now exposes its event schemas, so `@polar-sh/sdk` validates event metadata against them in `track()` and `events.ingest()`.

  `withTokens()` now also takes the `_llm` token breakdowns the API accepts, like `cache_read_input_tokens` and `reasoning_output_tokens`.

- fdfc905: `defineConfig` sections (`meters`, `benefits`, `customFields` and `products`) now take only an object keyed by ID. The `[key, definition]` tuple form is removed. `generateConfig` always writes objects, and fails when two entries in a section have the same key.

## 0.0.4

### Patch Changes

- c089add: A custom benefit's `note` is optional, so `generateConfig` and `polar init` handle custom benefits without a note.

## 0.0.3

### Patch Changes

- 4a0f24f: Benefits can be custom benefits, with `custom('Priority support').note('Email support@acme.com')`. The note is shown to customers who have the benefit. `generateConfig` writes existing custom benefits with `custom()`.
- f6f684e: Add `trialEndedReactivationPeriod` to `settings.subscriptions`: how long a customer can add a payment method after a trial ends without one, before the subscription is canceled. It takes the same options as `benefitRevocationGracePeriod`, like `'14 days'`, and defaults to 14 days.

## 0.0.2

### Patch Changes

- 86532ac: A setting left out of `settings` is now set to its default, the value a new organization gets, instead of keeping its current value. `polar config init` and `polar config reset` only write settings that differ from their default, and write an empty `settings` when none do, so apply still resets every setting to its default.
- c295c57: `.prices()` now rejects at type level a second fixed or free price, a second seat-based or unit-based price, and a meter charged by more than one price.
- cd680ef: Add `settings.subscriptions` to the config: `allowMultipleSubscriptions`, `prorationBehavior`, `benefitRevocationGracePeriod` and `preventTrialAbuse`. `benefitRevocationGracePeriod` takes the dashboard's options, like `'immediately'` or `'7 days'`. `polar config init` and `polar config reset` could not write a TypeScript config for an organization that has these settings.

## 0.0.1

### Patch Changes

- 24419ff: First release of `@polar-sh/config`: define your Polar products, meters and benefits as code with `defineConfig`.
