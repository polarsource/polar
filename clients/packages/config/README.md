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

## Custom fields

`customFields` declares the questions checkout asks, keyed by slug: `text`, `number`, `date`, `checkbox` and `select`. Each product lists the ones it asks for, in order. They're required unless wrapped in `optional()`.

```ts
export default defineConfig({
  meters: () => ({}),
  customFields: ({ text, number, date, checkbox, select }) => ({
    company: text('Company').placeholder('Acme Inc.').maxLength(100),
    seats: number('Seats').min(1).max(500),
    start: date('Start date').min('2026-01-01'),
    terms: checkbox('Terms').label('I accept the terms of service'),
    size: select('Team size', [
      ['small', '1-10'],
      ['large', '11+'],
    ]),
  }),
  products: ({ product, fixed }) => ({
    team: product('Team')
      .prices(fixed().amount(usd(50)))
      .recurring('monthly')
      .customFields((optional) => ['terms', 'company', optional('size')]),
  }),
})
```

Once `customFields` is given, it lists every custom field. A field you leave out leaves the catalog, though the answers customers gave are kept. Leave out `customFields` to keep the current fields. Changing a field creates a new version of it, and of every product that asks for it.

## Publishing

Check it, save it as a draft and publish it with the [Polar CLI](https://www.npmjs.com/package/@polar-sh/cli):

```sh
polar config validate
polar config draft
polar config publish
```
