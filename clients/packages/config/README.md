# @polar-sh/config

Define your Polar products, meters and benefits as code.

```sh
npm install @polar-sh/config zod
```

Events are described with any [Standard Schema](https://standardschema.dev) validator. The example below uses Zod, but Valibot, ArkType and Effect Schema work too.

`.withTokens()` adds LLM usage to an event as `_llm` (`vendor`, `model`, `input_tokens`, `output_tokens`, `total_tokens` and optionally `cached_input_tokens`), and `.withCosts()` adds what it cost you as `_cost` (`amount` in cents, `currency`). Meters on those events can then aggregate paths like `_llm.total_tokens` or `_cost.amount`.

```ts
// polar.config.ts
import { defineConfig, usd } from '@polar-sh/config'
import { z } from 'zod'

export default defineConfig({
  events: ({ event }) => ({
    tool_call: event(z.object({ tool: z.string() })),
    completion: event(z.object({ feature: z.string() }))
      .withTokens()
      .withCosts(),
  }),
  meters: ({ meter, events }) => ({
    tool_call: meter('Tool calls').on(events.tool_call).count(),
    tokens: meter('Tokens')
      .on(events.completion)
      .unit('token')
      .sum('_llm.total_tokens'),
  }),
  products: ({ product, fixed }) => ({
    pro: product('Pro')
      .prices(fixed().amount(usd(20)))
      .recurring('monthly'),
  }),
})
```

Check it, save it as a draft and publish it with the [Polar CLI](https://www.npmjs.com/package/@polar-sh/cli):

```sh
polar config validate
polar config draft
polar config publish
```

## Syntax reference

- [`defineConfig`](#defineconfig)
- [Events](#events)
- [Meters](#meters)
  - [Filters](#filters)
- [Benefits](#benefits)
- [Products](#products)
  - [Prices](#prices)
- [Custom fields](#custom-fields)
- [Organization settings](#organization-settings)
- [Utilities](#utilities)
  - [Money](#money)
  - [Shared modifiers](#shared-modifiers)
  - [Keys and names](#keys-and-names)

Every builder is immutable: each method returns a new builder, so you can store a partial chain in a variable and reuse it.

### `defineConfig`

```ts
import { defineConfig } from '@polar-sh/config'

export default defineConfig({
  events: ({ event }) => ({ ... }),
  meters: ({ meter, events }) => ({ ... }),
  benefits: ({ flag, credits, slackChannel, custom }) => ({ ... }),
  products: ({ product, free, fixed, seats, units, tier, meter }) => ({ ... }),
  customFields: ({ text, number, date, checkbox, select }) => ({ ... }),
  settings: { ... },
})
```

Every section is optional. Each section except `settings` is a function that receives its helpers and returns its entries, keyed by external ID.

Sections reference each other by key, and TypeScript checks the references: a benefit's meter, and a product's prices, benefits and custom fields.

`defineConfig` returns a config whose `toJSON()` gives the payload the Polar CLI sends to the API.

### Events

The events your app sends. Meters measure them.

```ts
events: ({ event }) => ({
  signup: event(),                                       // no metadata
  api_call: event(z.object({ endpoint: z.string(), duration_ms: z.number() })),
  completion: event(z.object({ feature: z.string() }))
    .withTokens()
    .withCosts(),
}),
```

| Syntax          | Meaning                                                                                                                                                                          |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `event()`       | An event with no metadata.                                                                                                                                                       |
| `event(schema)` | An event whose metadata is described by a [Standard Schema](https://standardschema.dev) object schema (Zod, Valibot, ArkType, Effect Schema via `Schema.toStandardSchemaV1`, …). |
| `.withTokens()` | Adds LLM usage as `_llm`: `vendor`, `model`, `input_tokens`, `output_tokens`, `total_tokens`, and optionally `cached_input_tokens`, `prompt`, `response`.                        |
| `.withCosts()`  | Adds what the event cost you as `_cost`: `amount` in cents (up to 12 decimal places) and `currency: 'usd'`.                                                                      |

Metadata values must be strings, numbers or booleans. `name`, `source`, `timestamp`, `_llm` and `_cost` are reserved property names.

### Meters

What usage to measure. A meter picks events, optionally filters them, and aggregates them.

```ts
meters: ({ meter, events }) => ({
  api_calls: meter('API calls').on(events.api_call).count(),
  slow_calls: meter('Slow calls')
    .on(events.api_call)
    .where(gt(events.api_call.duration_ms, 1000))
    .count(),
  tokens: meter('Tokens')
    .on(events.completion)
    .unit('token')
    .sum('_llm.total_tokens'),
}),
```

`meter(name?)` starts a meter. The name defaults to its key. Then chain:

| Method                                | Meaning                                                                                                                              |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `.on(events.a, events.b, …)`          | The events to measure. With more than one, aggregations can only use properties all of them have.                                    |
| `.where(condition)`                   | Only measures events that match. Calling it again adds another condition with AND. See [Filters](#filters).                          |
| `.unit('scalar')`                     | Default. Prices display per unit, like $0.05 / unit.                                                                                 |
| `.unit('token')`                      | Prices display per million tokens, like $20.00 / 1M tokens.                                                                          |
| `.unit('custom', label, multiplier?)` | Prices display with your label, optionally per `multiplier` units: `.unit('custom', 'requests', 1000)` shows $5.00 / 1,000 requests. |

End the chain with one aggregation:

| Aggregation         | Result                                       |
| ------------------- | -------------------------------------------- |
| `.count()`          | The number of matching events.               |
| `.sum(property)`    | The total of a number property.              |
| `.max(property)`    | The largest value of a number property.      |
| `.min(property)`    | The smallest value of a number property.     |
| `.avg(property)`    | The average of a number property.            |
| `.unique(property)` | The number of distinct values of a property. |

Properties are paths into the event's metadata, like `'duration_ms'` or `'_llm.total_tokens'`. They're type-checked against the event schema.

`.unit()` only changes how prices display, not what's billed. `.metadata()` and `.deprecated()` can go after the aggregation. See [Shared modifiers](#shared-modifiers).

Without `.on()`, a meter matches every event, so filter by name yourself with plain string properties: `meter().where(eq('name', 'api_call')).count()`.

#### Filters

Import filter helpers from the package:

```ts
import {
  and,
  or,
  eq,
  ne,
  gt,
  gte,
  lt,
  lte,
  like,
  notLike,
} from '@polar-sh/config'
```

| Helper                    | Matches events where                          |
| ------------------------- | --------------------------------------------- |
| `eq(property, value)`     | the property equals the value                 |
| `ne(property, value)`     | the property doesn't equal the value          |
| `gt(property, number)`    | the number property is greater than the value |
| `gte(property, number)`   | the number property is at least the value     |
| `lt(property, number)`    | the number property is less than the value    |
| `lte(property, number)`   | the number property is at most the value      |
| `like(property, text)`    | the text property contains the value          |
| `notLike(property, text)` | the text property doesn't contain the value   |
| `and(...conditions)`      | every condition matches                       |
| `or(...conditions)`       | any condition matches                         |

`property` is either a reference from `events`, like `events.api_call.endpoint` or `events.completion._llm.model`, which checks the value's type, or a plain string path. Values are strings (up to 1,000 characters), 32-bit integers or booleans.

Inside `and()` and `or()`, an event reference on its own matches that event's name, and a condition on `events.x.property` only applies to event `x` when the meter is on more than one event:

```ts
meter('Input tokens')
  .on(events.completion, events.embedding)
  .where(or(eq(events.completion.streamed, true), events.embedding))
  .sum('input_tokens')
```

### Benefits

What customers get. Products grant them.

```ts
benefits: ({ flag, credits, slackChannel, custom }) => ({
  api_access: flag('API access'),
  included_calls: credits('1,000 calls').meter('api_calls').units(1000).rollover(),
  support_channel: slackChannel('Support channel')
    .integration('<slack integration id>')
    .channel('acme-{customer_name}')
    .welcome('Welcome!')
    .invite('U012ABCDEF'),
  priority_support: custom('Priority support').note('Email support@acme.com'),
}),
```

| Benefit       | Syntax                                                                                                                                                                                                                                                             |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Feature flag  | `flag(name?)` — a feature your app checks a customer has.                                                                                                                                                                                                          |
| Meter credits | `credits(name?).meter(meterKey).units(n)` — `n` credits per cycle (or once, for a one-time product), used before usage is charged. Add `.rollover()` to carry unused credits over instead of expiring them.                                                        |
| Slack channel | `slackChannel(name?).integration(id).channel(template)` — a Slack Connect channel shared with each customer. Channels are private and archived on revoke by default. Chain `.publicChannel()`, `.welcome(message)`, `.keepOnRevoke()`, `.invite(...slackUserIds)`. |
| Custom        | `custom(name?)` — anything else. `.note(text)` is shown to customers who have the benefit.                                                                                                                                                                         |

All benefits support `.metadata()` and `.deprecated()`. All except `slackChannel` support `.private()` and `.public()`.

### Products

What customers buy. A product needs `.prices(…)` and either `.recurring(…)` or `.once()`.

```ts
products: ({ product, free, fixed, seats, units, tier, meter }) => ({
  pro: product('Pro')
    .description('Everything in **Hobby**, plus more.')
    .prices(fixed().amount(usd(20)), meter('api_calls').flat().amount(usd(0.01)))
    .recurring('monthly')
    .trial(14, 'days')
    .grants(['api_access', 'included_calls'])
    .customFields((optional) => ['terms', optional('company')]),
}),
```

| Method                                                   | Meaning                                                                                                                                                                                                     |
| -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `product(name?)`                                         | Starts a product. The name defaults to its key.                                                                                                                                                             |
| `.prices(...prices)`                                     | The product's prices. See [Prices](#prices).                                                                                                                                                                |
| `.recurring(cadence)`                                    | Bills `'daily'`, `'weekly'`, `'monthly'` or `'yearly'`.                                                                                                                                                     |
| `.recurring(count, interval)`                            | Bills every `count` intervals, like `.recurring(3, 'months')`. Intervals are `'day'`, `'week'`, `'month'`, `'year'` or their plurals.                                                                       |
| `.once()`                                                | A one-time purchase that grants access forever. One-time products can't have metered prices, trials or meter cycles.                                                                                        |
| `.trial(count, interval, { requirePaymentMethod? })`     | A free trial before the first charge, like `.trial(14, 'days')`. Pass `{ requirePaymentMethod: false }` to allow starting it without a payment method. Only available on `.recurring()` products.           |
| `.meterCycle(cadence)` or `.meterCycle(count, interval)` | Invoices usage, resets meters and grants credits on its own cycle, separately from billing. It must divide the billing cycle evenly, like monthly within yearly. Only available on `.recurring()` products. |
| `.grants([...benefitKeys])`                              | The benefits customers get. Polar grants and revokes them automatically.                                                                                                                                    |
| `.customFields([...keys])`                               | The custom fields checkout asks, in order. Fields are required unless wrapped with `optional`: `.customFields((optional) => ['terms', optional('company')])`.                                               |
| `.description(markdown)`                                 | Shown on the checkout page. Supports Markdown.                                                                                                                                                              |

Products also support `.private()`, `.public()`, `.metadata()` and `.deprecated()`.

#### Prices

Price helpers are passed to the `products` section. Each price lists one amount per currency, and every price in a product must use the same currencies.

```ts
free()
fixed().amount(usd(20), eur(18))
seats().flat().amount(usd(10))
units().flat().amount(usd(5)).label('device', 'devices')
meter('api_calls')
  .flat()
  .amount(perThousand(usd(1)))
```

| Price    | Syntax                                                                                                                                                              |
| -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Free     | `free()` — 0 in each currency the product's other prices use (or the default currency).                                                                             |
| Fixed    | `fixed().amount(...amounts)` — one set amount.                                                                                                                      |
| Per seat | `seats()` then `.flat().amount(...)`, `.graduated(...tiers)` or `.volume(...tiers)`. The buyer assigns seats to team members, who each get the product's benefits.  |
| Per unit | `units()` then `.flat().amount(...)`, `.graduated(...tiers)` or `.volume(...tiers)`. Customers pick a quantity up front and get each benefit once.                  |
| Metered  | `meter(meterKey)` then `.flat().amount(...)`, `.graduated(...tiers)` or `.volume(...tiers)`. Charges for what the meter recorded, billed at the end of each period. |

**Seat and unit prices** also take `.min(n)` (the smallest quantity, default 1) and `.max(n)` (the largest, unlimited by default). On `.flat()` they can go before `.amount()`. Unit prices take `.label(singular, plural)` for the name shown at checkout, in the portal and on invoices.

**Metered prices** take `.cap(...amounts)`: the most a customer pays for that usage per period. A flat metered rate must be above 0. Metered amounts can use `per()`, `perThousand()` and `perMillion()` for sub-cent rates.

All prices except `free()` take `.tax('location' | 'inclusive' | 'exclusive')`, which overrides the organization's tax setting. `'location'` excludes tax in the US, Canada and India and includes it elsewhere.

**Tiers.** `.graduated()` charges each tier's rate for the units in that tier. `.volume()` charges every unit at the rate of the tier the total falls in.

```ts
seats().graduated(
  tier().max(5).amount(usd(20)), // seats 1–5
  tier().max(10).amount(usd(18)), // seats 6–10
  tier().amount(usd(15)), // 11 and up
)

meter('tokens').graduated(
  tier().included(1_000_000), // first 1M free
  tier().amount(perMillion(usd(3))),
)
```

| Tier                   | Meaning                                                                                            |
| ---------------------- | -------------------------------------------------------------------------------------------------- |
| `tier().max(lastUnit)` | The last unit the tier covers. The next tier starts after it. Only the last tier may leave it out. |
| `.amount(...amounts)`  | The rate for each unit in the tier, one per currency.                                              |
| `.free()`              | 0 in each currency the other tiers use.                                                            |
| `tier().included(n)`   | The first `n` units are free. Graduated only.                                                      |

Tier bounds must increase. A metered price's last tier must be unbounded.

**Combining prices.** In each currency, a product can have at most one fixed or free price, at most one seat-based or unit-based price (not both), and any number of metered prices on different meters. Metered prices stack on top of the others.

### Custom fields

Extra fields for the checkout form, like a company name or a terms checkbox. Add them to a product with [`.customFields()`](#products).

```ts
customFields: ({ text, number, date, checkbox, select }) => ({
  company: text('Company name').placeholder('Acme Inc.').maxLength(100),
  team_size: number('Team size').min(1).max(10_000),
  start_date: date('Start date').min('2026-01-01'),
  terms: checkbox('I accept the terms'),
  plan_type: select('Plan type', { personal: 'Personal', business: 'Business' }),
}),
```

| Helper                                       | Extra methods                                                                                                                                     |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `text(name?)`                                | `.textarea()`, `.minLength(n)`, `.maxLength(n)`, `.placeholder(text)`                                                                             |
| `number(name?)`                              | `.min(n)`, `.max(n)`, `.placeholder(text)`                                                                                                        |
| `date(name?)`                                | `.min('YYYY-MM-DD')`, `.max('YYYY-MM-DD')`, `.placeholder(text)`                                                                                  |
| `checkbox(name?)`                            | A required checkbox must be ticked.                                                                                                               |
| `select(options)` or `select(name, options)` | `.placeholder(text)`. Options are `{ value: label }` or `[value, label]` tuples, in display order. Use tuples when a value looks like an integer. |

Every field also has `.label(text)` (the label on the checkout form, instead of the name), `.help(text)` (help text) and `.metadata()`.

### Organization settings

Only list the settings you want to change from Polar's defaults. The rest use the default. Without `settings`, the organization keeps its current settings.

```ts
settings: {
  payments: {
    currency: 'eur',      // default presentment currency: every active product needs a price in it
    tax: 'location',      // 'location' | 'inclusive' | 'exclusive'
  },
  subscriptions: {
    allowMultipleSubscriptions: false,
    prorationBehavior: 'prorate', // 'invoice' | 'prorate' | 'next_period' | 'reset' | 'auto'
    benefitRevocationGracePeriod: '7 days',
    trialEndedReactivationPeriod: '14 days',
    preventTrialAbuse: true,
  },
  customerPortal: {
    allowPlanChanges: true,
    allowUnitChanges: true,
    allowSeatManagement: true,
    allowPausing: false,
    allowEmailChanges: true,
    showMeteredUsage: true,
  },
  customerNotifications: {
    sendOrderConfirmation: true,
    sendSubscriptionConfirmation: true,
    sendTrialConversionReminder: true,
    sendTrialConverted: true,
    sendRenewalReminder: true,
    sendSubscriptionCycled: true,
    sendCardExpiring: true,
    sendSubscriptionPastDue: true,
    sendSubscriptionUpdated: true,
    sendSubscriptionPaused: true,
    sendSubscriptionResumed: true,
    sendSubscriptionCanceled: true,
    sendSubscriptionUncanceled: true,
    sendSubscriptionRevoked: true,
  },
}
```

`benefitRevocationGracePeriod` and `trialEndedReactivationPeriod` take `'immediately'`, `'2 days'`, `'7 days'`, `'14 days'` or `'21 days'`.

### Utilities

#### Money

```ts
import {
  usd,
  eur,
  currency,
  per,
  perThousand,
  perMillion,
} from '@polar-sh/config'
```

Amounts are in the currency's major unit: `usd(20)` is $20.00, `usd(0.5)` is $0.50 and `jpy(1000)` is ¥1,000. TypeScript rejects literals with more decimals than the currency has, like `usd(0.381)` or `jpy(1.5)`, and negative amounts.

| Helper                                                                      | Meaning                                                                          |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `usd`, `eur`, `gbp`, `cad`, `aud`, `chf`, `jpy`, `krw`, `brl`, `inr`, `ils` | Shortcuts for common currencies.                                                 |
| `lira`                                                                      | Turkish lira (`try` is a reserved word).                                         |
| `currency(code)`                                                            | Any other supported currency, like `const sek = currency('sek')`.                |
| `perThousand(money)`                                                        | Charges the amount per 1,000 units: `perThousand(usd(1))`.                       |
| `perMillion(money)`                                                         | Charges the amount per 1,000,000 units.                                          |
| `per(units, money)`                                                         | Charges the amount per a power of ten up to 10¹²: `per(1_000_000_000, usd(75))`. |

`per`, `perThousand` and `perMillion` are only accepted by metered prices.

#### Shared modifiers

| Modifier                    | Available on                               | Meaning                                                                                                                                                                                                                     |
| --------------------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `.metadata({ key: value })` | meters, custom fields, benefits, products  | Your own key-value data, stored in Polar. Up to 50 keys of 1–40 characters. Values are strings (1–500 characters), numbers or booleans. Call it once.                                                                       |
| `.private()`                | benefits (except Slack channels), products | Hides it from the customer portal.                                                                                                                                                                                          |
| `.public()`                 | same                                       | Shows it in the customer portal. The default.                                                                                                                                                                               |
| `.deprecated()`             | meters, benefits, products                 | Keeps it for existing customers, but nothing active can reference it. Only a deprecated product can grant a deprecated benefit or price by a deprecated meter, and only a deprecated benefit can credit a deprecated meter. |

#### Keys and names

- External IDs (the keys of `meters`, `benefits` and `products`) use letters, digits, `_`, `-`, `.` and `:`, and start with a letter or digit.
- Custom field keys use lowercase letters, digits, `-` and `_`.
- Names default to the key. Pass a name when the key doesn't fit the name rules: meter names need at least 3 characters, benefit names 3–42 and product names 3–64.

## Building with a coding agent

Polar has skills for coding agents that cover setup, checkout, webhooks, billing config, testing and migrations. Install them with the [Polar CLI](https://polar.sh/docs/integrate/cli/introduction):

```bash
polar agent setup
```

Or read them at [polarsource/agent-toolkit](https://github.com/polarsource/agent-toolkit).
