# Examples

Ingest usage events from your application with `@polar-sh/ingestion`. [Meters](https://polar.sh/docs/features/usage-based-billing/meters) aggregate those events into usage per customer, which you can use to charge customers with [metered prices](https://polar.sh/docs/features/usage-based-billing/billing), grant [credits](https://polar.sh/docs/features/usage-based-billing/credits), and show usage in the Customer Portal.

Each example is a Next.js route handler.

## Before you start

1. Create an [Organization Access Token](https://polar.sh/docs/integrate/oat) and store it in `POLAR_ACCESS_TOKEN`.
2. Install the package:

   ```bash
   pnpm add @polar-sh/ingestion @polar-sh/sdk
   ```

   The examples need `@polar-sh/sdk` 1.4.0 or later.

3. Create one Polar client and share it across your app. It buffers events and sends them to Polar in batches:

   ```typescript
   import { Ingestion } from '@polar-sh/ingestion'
   import { createPolar } from '@polar-sh/sdk/2026-10'

   const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

   const ingestion = Ingestion(polar)
   ```

4. [Create a meter](https://polar.sh/docs/features/usage-based-billing/meters) that filters on the event name used in the example, for example `ai_usage`.

## Identify the customer

Every event belongs to a customer. Pass one of these to `client()`:

- `external_customer_id`: your user's ID, as stored in your database.
- `customer_id`: the Polar customer ID.

The examples use `external_customer_id: 'user_123'`. Replace it with the ID of the signed-in user.

## Strategies

A strategy wraps something you already use, like an LLM client or an S3 client, and ingests an event every time it's used.

| Example                                  | Strategy               | Tracks                           |
| ---------------------------------------- | ---------------------- | -------------------------------- |
| [`llm/`](#llm-strategy)                  | LLM Strategy           | Tokens used by every LLM call    |
| [`s3.ts`](./s3.ts)                       | S3 Strategy            | Bytes uploaded to S3             |
| [`stream.ts`](./stream.ts)               | Stream Strategy        | Bytes that pass through a stream |
| [`opentelemetry.ts`](./opentelemetry.ts) | OpenTelemetry exporter | Spans you already record         |
| [`events.ts`](./events.ts)               | None                   | Events you build yourself        |

## Send buffered events

Events wait in the buffer until it sends the next batch, so make sure they leave before your process stops:

- **Serverless**, like Vercel or AWS Lambda: flush before the function is frozen. In a Next.js route handler, call `after(() => polar.flush())` as the examples do. Elsewhere, `await polar.flush()` before you return.
- **Long-running servers**, like Express or Fastify: the buffer sends batches on its own. Call `await polar.close()` when the server shuts down.

See [Delivery](https://github.com/polarsource/polar/tree/main/sdk/typescript#delivery) in the SDK docs for retries, timeouts and delivery errors.

## LLM Strategy

The LLM Strategy ingests the tokens used by every model call, so you can charge customers for AI usage and see what each of them costs you in [Cost Insights](https://polar.sh/docs/features/cost-insights/introduction).

### Choose your AI library

Pass a model, an adapter or a client to `LLMStrategy`. `client()` gives you back the same thing, ready to use.

| Library                                                                                 | Pass                                                                       | Example                                                                                                              |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| [AI SDK](https://ai-sdk.dev) 5, 6 and 7                                                 | A model, like `openai('gpt-4o')`                                           | [`ai-sdk.ts`](./llm/ai-sdk.ts), [`ai-sdk-stream.ts`](./llm/ai-sdk-stream.ts)                                         |
| [TanStack AI](https://tanstack.com/ai) 1.x                                              | A text adapter, like `openaiText('gpt-4o')`                                | [`tanstack-ai.ts`](./llm/tanstack-ai.ts)                                                                             |
| [OpenAI SDK](https://github.com/openai/openai-node) 7.x                                 | A client, `new OpenAI()`                                                   | [`openai-responses.ts`](./llm/openai-responses.ts), [`openai-chat-completions.ts`](./llm/openai-chat-completions.ts) |
| [Anthropic SDK](https://github.com/anthropics/anthropic-sdk-typescript) 0.130 and later | A client, `new Anthropic()`                                                | [`anthropic.ts`](./llm/anthropic.ts)                                                                                 |
| [Effect AI](https://effect.website) with `effect` 4.2 and later                         | Nothing. Provide `PolarMetering.layer()` from `@polar-sh/ingestion/effect` | [`effect.ts`](./llm/effect.ts)                                                                                       |

Every model call is ingested as its own event, including each step of a tool loop and structured output. With the AI SDK and TanStack AI, you pick the model when you set up the strategy. With the OpenAI and Anthropic SDKs, you pick it on each call.

### Add a cost

Use `cost()` to attach what each call cost you, so it shows up in Cost Insights. The amount is in cents and can have decimals.

```typescript
const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(openai('gpt-4o')))
  .cost((ctx) => ({ amount: ctx._llm.totalTokens * 0.0005, currency: 'usd' }))
  .ingest('ai_usage')
```

Providers usually charge less for `cacheReadInputTokens` and more for `outputTokens`, so split the amount by token type to match your bill.

With a model from the [Vercel AI Gateway](https://vercel.com/docs/ai-gateway) you don't need `cost()`. The gateway reports what each call cost, and the strategy adds it to the event. See [`ai-gateway.ts`](./llm/ai-gateway.ts).

The gateway charges nothing for a call made with your own provider key, so those events have no cost unless you set `cost()`.

TanStack AI adapters that report a cost, like `openRouterText()` from `@tanstack/ai-openrouter`, work the same way.

### Change the event metadata

The event name is the first argument to `ingest()`. Pass a function as the second argument to send your own metadata instead.

```typescript
const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(openai('gpt-4o')))
  .ingest('ai_usage', (ctx) => ({
    model: ctx._llm.model,
    tokens: ctx._llm.totalTokens,
    feature: 'support_chat',
  }))
```

Your metadata replaces the default metadata, so `_llm` is no longer sent. `_cost` is still sent when you set `cost()` or the Vercel AI Gateway, OpenRouter, Router or a TanStack AI adapter reports a cost.

Both functions receive the token usage of the call in `ctx._llm`: `vendor`, `model`, `inputTokens`, `uncachedInputTokens`, `outputTokens` and `totalTokens`, plus `cacheReadInputTokens`, `cacheWriteInputTokens`, `cacheWrite1hInputTokens` and `reasoningOutputTokens` when the provider reports them. `inputTokens` includes the cache reads and writes.

### Ingestion Payload

```json
{
  "name": "ai_usage",
  "external_customer_id": "user_123",
  "metadata": {
    "strategy": "LLM",
    "_cost": {
      "amount": 0.15,
      "currency": "usd"
    },
    "_llm": {
      "input_tokens": 100,
      "uncached_input_tokens": 90,
      "cache_read_input_tokens": 10,
      "output_tokens": 200,
      "total_tokens": 300,
      "vendor": "openai",
      "model": "gpt-4o-2024-08-06"
    }
  }
}
```

`_cost` is only sent when you set `cost()` or the Vercel AI Gateway, OpenRouter, Router or a TanStack AI adapter reports a cost.

## With an access token

You can also pass an access token to `Ingestion()` instead of the client. This sends every event in its own request, right when it happens:

```typescript
const llmIngestion = Ingestion({ accessToken: process.env.POLAR_ACCESS_TOKEN })
  .strategy(new LLMStrategy(openai('gpt-4o')))
  .ingest('ai_usage')
```

To switch, create the client and pass `polar` instead. The rest of your code stays the same.
