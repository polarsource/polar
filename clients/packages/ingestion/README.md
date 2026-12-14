# @polar-sh/ingestion

Send usage events to Polar from the code you already have. A strategy wraps your LLM client, S3 client, stream or timer, and ingests an event every time it's used. [Meters](https://polar.sh/docs/features/usage-based-billing/meters) then turn those events into usage per customer.

## Setup

Requires Node 24 or later and `@polar-sh/sdk` 1.4.0 or later.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk
```

Create an [Organization Access Token](https://polar.sh/docs/integrate/oat), then create one Polar client and share it across your app. It buffers events and sends them to Polar in batches.

```typescript
// polar.ts
import { createPolar } from '@polar-sh/sdk/2026-10'

export const polar = createPolar({
  accessToken: process.env.POLAR_ACCESS_TOKEN!,
})
```

Every snippet below imports `polar` from this file.

## Ingest events

Pass `polar` to `Ingestion()` and send events yourself.

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { polar } from './polar'

await Ingestion(polar).ingest([
  {
    name: 'api_request',
    // Your user's ID, as stored in your database. Or pass the Polar customer ID as `customer_id`
    external_customer_id: 'user_123',
    metadata: {
      route: '/search',
    },
  },
])
```

Add `_cost` to the metadata to see what each event cost you in [Cost Insights](https://polar.sh/docs/features/cost-insights/introduction#cost-events). The amount is in cents.

```typescript
metadata: {
  route: '/search',
  _cost: { amount: 2, currency: 'usd' },
},
```

## Send buffered events

Events wait in the buffer until it sends the next batch, so make sure they leave before your process stops.

On serverless platforms like Vercel or AWS Lambda, flush before the function is frozen. In a Next.js route handler, call `after(() => polar.flush())` as the snippets below do. Elsewhere, `await polar.flush()` before you return.

On long-running servers like Express or Fastify, the buffer sends batches on its own. Call `await polar.close()` when the server shuts down.

See [Delivery](https://github.com/polarsource/polar/tree/main/sdk/typescript#delivery) in the SDK docs for retries, timeouts and delivery errors.

## Strategies

Runnable examples for every strategy, and every way to set up the LLM strategy, are in [`examples/`](./examples).

Every strategy has a `client()` that takes the customer to bill, the same way an event does: `external_customer_id` for your own user ID, or `customer_id` for the Polar customer ID. When the customer is a team, add `external_member_id` (or `member_id` with `customer_id`) to attribute the usage to one of its members.

```typescript
llmIngestion.client({
  external_customer_id: 'team_123',
  external_member_id: 'user_456',
})
```

`client()` also takes an actor from `polar.actor()`, if you already have one.

```typescript
const actor = polar.actor({ external_customer_id: 'user_123' })

llmIngestion.client(actor)
```

### LLM Strategy

Wrap any LLM model from the `@ai-sdk/*` library, a TanStack AI text adapter, or an OpenAI or Anthropic client, to ingest the tokens used by every model call.

Works with AI SDK 5, 6 and 7, TanStack AI 1.x, the OpenAI SDK 7.x, and the Anthropic SDK 0.130 and later. For Effect AI, see [Effect AI](#effect-ai).

```
pnpm add @polar-sh/ingestion @polar-sh/sdk ai @ai-sdk/openai
```

```typescript
import { openai } from '@ai-sdk/openai'
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { generateText } from 'ai'
import { after } from 'next/server'
import { polar } from './polar'

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(openai('gpt-4o')))
  // Optional: what the call cost you, in cents
  .cost((ctx) => ({ amount: ctx._llm.totalTokens * 0.0005, currency: 'usd' }))
  .ingest('ai_usage')

export async function POST(req: Request) {
  const { prompt } = await req.json()

  // The wrapped model. Every call made with it is ingested for this customer
  const model = llmIngestion.client({ external_customer_id: 'user_123' })

  const { text } = await generateText({ model, prompt })

  after(() => polar.flush())

  return Response.json({ text })
}
```

#### Vercel AI Gateway

Pass a model from the [Vercel AI Gateway](https://vercel.com/docs/ai-gateway) and you don't need `cost()`. The gateway reports what each call cost, and the strategy adds it to the event.

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { gateway } from 'ai'
import { polar } from './polar'

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(gateway('openai/gpt-4o')))
  .ingest('ai_usage')
```

The cost is what the gateway charged for the call, including the tools it ran for you, like web search. `cost()` still takes precedence if you set it. This only works with an AI SDK model: an OpenAI or Anthropic client pointed at the gateway doesn't get the cost back.

The gateway charges nothing for a call made with your own provider key, so those events have no cost unless you set `cost()`.

#### Router

[Router](https://docs.router.com/) reports what each call to its Responses API cost, so you don't need `cost()`. Point an OpenAI client or an `@ai-sdk/openai` model at it, and the strategy adds the cost to the event.

```typescript
import { createOpenAI } from '@ai-sdk/openai'
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { polar } from './polar'

const router = createOpenAI({
  name: 'router',
  baseURL: 'https://api.router.com/v1',
  apiKey: process.env.ROUTER_API_KEY,
})

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(router('gpt-5-mini')))
  .ingest('ai_usage')
```

With an OpenAI client, pass `new OpenAI({ baseURL: 'https://api.router.com/v1', apiKey: process.env.ROUTER_API_KEY })` and call `responses.create()`. With an AI SDK model, the cost needs AI SDK 6 or later.

The cost is the provider's list price, including prompt caching, even when the call used your own provider key. Router doesn't report a cost for Chat Completions or Anthropic Messages, so set `cost()` if you call those.

#### TanStack AI

Pass a TanStack AI text adapter instead of a model. `client()` returns the adapter, ready for `chat()`. Every model call in a tool loop, and structured output, is ingested as its own event.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk @tanstack/ai @tanstack/ai-openai
```

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { chat } from '@tanstack/ai'
import { openaiText } from '@tanstack/ai-openai'
import { after } from 'next/server'
import { polar } from './polar'

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(openaiText('gpt-4o')))
  .ingest('ai_usage')

export async function POST(req: Request) {
  const { messages, threadId } = await req.json()

  const adapter = llmIngestion.client({ external_customer_id: 'user_123' })

  const { text } = await chat({ adapter, threadId, messages, stream: false })

  after(() => polar.flush())

  return Response.json({ text })
}
```

With an adapter that reports what each call cost, like `openRouterText()` from `@tanstack/ai-openrouter`, you don't need `cost()`. The strategy adds the reported cost to the event, as it does for the Vercel AI Gateway. With your own provider key (BYOK), the event has a cost only when OpenRouter also reports what the provider charged. `cost()` still takes precedence if you set it.

#### OpenAI SDK

Pass an `openai` client. `client()` returns a copy of it, and every Chat Completions or Responses call made with that copy is ingested, including `parse()`, `stream()`, `runTools()` and `responses.compact()`. OpenAI only reports the usage of a streamed chat completion when asked, so `stream_options: { include_usage: true }` is added to those requests unless you set it yourself. The stream then ends with one extra chunk whose `choices` is empty. Only the call that generates is ingested, so retrieving a response later doesn't count it again, and a background response (`background: true`) isn't ingested.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk openai
```

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { after } from 'next/server'
import OpenAI from 'openai'
import { polar } from './polar'

// Cents per million tokens
const prices: Record<
  string,
  { input: number; cachedInput: number; output: number }
> = {
  'gpt-4o-2024-08-06': { input: 250, cachedInput: 125, output: 1000 },
  'gpt-4o-mini-2024-07-18': { input: 15, cachedInput: 7.5, output: 60 },
}

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(new OpenAI()))
  // The model is picked per call, and model is the dated name the API reports.
  // inputTokens includes the cached tokens, which OpenAI bills at a lower rate
  .cost(({ _llm }) => {
    const price = prices[_llm.model]
    const cached = _llm.cacheReadInputTokens ?? 0

    return {
      amount: price
        ? ((_llm.inputTokens - cached) * price.input +
            cached * price.cachedInput +
            _llm.outputTokens * price.output) /
          1_000_000
        : 0,
      currency: 'usd',
    }
  })
  .ingest('ai_usage')

export async function POST(req: Request) {
  const { prompt } = await req.json()

  const openai = llmIngestion.client({ external_customer_id: 'user_123' })

  const response = await openai.responses.create({
    model: 'gpt-4o',
    input: prompt,
  })

  after(() => polar.flush())

  return Response.json({ text: response.output_text })
}
```

#### Anthropic SDK

Pass an `@anthropic-ai/sdk` client. `client()` returns a copy of it, and every Messages call made with that copy is ingested, streamed or not, including `messages.stream()`, `messages.parse()`, the tool runner and `beta.messages`. Anthropic reports cache reads and writes apart from the input tokens, so both are added to `inputTokens`, and also reported as `cacheReadInputTokens` and `cacheWriteInputTokens`. Anthropic bills cache writes above the input rate (1.25x for a 5-minute cache, 2x for a 1-hour cache), so the cost example below, which prices them as plain input tokens, comes out a little low when you use prompt caching. A streamed message is ingested when it finishes, so a stream you abort isn't. Token counting and message batches aren't ingested. The Bedrock and Vertex clients are untested.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk @anthropic-ai/sdk
```

```typescript
import Anthropic from '@anthropic-ai/sdk'
import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { after } from 'next/server'
import { polar } from './polar'

// Cents per million tokens
const prices: Record<
  string,
  { input: number; cachedInput: number; output: number }
> = {
  'claude-opus-5-5': { input: 400, cachedInput: 20, output: 2000 },
  'claude-sonnet-5-5': { input: 200, cachedInput: 10, output: 1000 },
}

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(new Anthropic()))
  // The model is picked per call, and model is the name the API reports.
  // inputTokens includes the cached tokens, which Anthropic bills at a lower rate
  .cost(({ _llm }) => {
    const price = prices[_llm.model]
    const cached = _llm.cacheReadInputTokens ?? 0

    return {
      amount: price
        ? ((_llm.inputTokens - cached) * price.input +
            cached * price.cachedInput +
            _llm.outputTokens * price.output) /
          1_000_000
        : 0,
      currency: 'usd',
    }
  })
  .ingest('ai_usage')

export async function POST(req: Request) {
  const { prompt } = await req.json()

  const anthropic = llmIngestion.client({ external_customer_id: 'user_123' })

  const text = await anthropic.messages
    .stream({
      model: 'claude-opus-5-5',
      max_tokens: 64000,
      messages: [{ role: 'user', content: prompt }],
    })
    .finalText()

  after(() => polar.flush())

  return Response.json({ text })
}
```

#### Effect AI

Meter Effect AI `LanguageModel` calls (`generateText`, `generateObject`, `streamText` and `Chat`) across any `@effect/ai-*` provider by providing `PolarMetering.layer()` next to your model layer instead of wrapping the model. It reads usage through Effect AI's `Telemetry.CurrentSpanTransformer` and sends the same event shape as the LLM Strategy. Requires `effect` 4.2 or later.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk effect @effect/ai-openai
```

```typescript
import { OpenAiClient, OpenAiLanguageModel } from '@effect/ai-openai'
import { PolarMetering } from '@polar-sh/ingestion/effect'
import { Config, Effect, Layer } from 'effect'
import { LanguageModel } from 'effect/ai'
import { FetchHttpClient } from 'effect/http'
import { polar } from './polar'

const OpenAi = OpenAiClient.layerConfig({
  apiKey: Config.Redacted('OPENAI_API_KEY'),
}).pipe(Layer.provide(FetchHttpClient.layer))

const AppLive = Layer.mergeAll(
  OpenAiLanguageModel.model('gpt-5'),
  PolarMetering.layer({
    polar,
    eventName: 'ai_usage',
    // Optional: what the call cost you, in cents
    cost: (ctx) => ({ amount: ctx._llm.totalTokens * 0.0005, currency: 'usd' }),
  }),
).pipe(Layer.provide(OpenAi))

const program = LanguageModel.generateText({ prompt: 'Hello' }).pipe(
  // Every model call inside this effect is ingested for this customer
  PolarMetering.withCustomer({ external_customer_id: 'user_123' }),
)

await Effect.runPromise(program.pipe(Effect.provide(AppLive)))
```

A call is only ingested when it has both a customer and an event name. Otherwise it's skipped silently. Set the customer once at the request boundary with `withCustomer()`, override the event for specific calls with `withEvent()`, or exclude a call with `unmetered` (even inside a customer or event scope):

```typescript
const summarize = LanguageModel.generateText({ prompt: 'Summarize' }).pipe(
  PolarMetering.withEvent('ai_summary'),
)

const chat = LanguageModel.generateText({ prompt }).pipe(
  PolarMetering.withEvent('ai_chat', {
    metadata: () => ({ feature: 'chat' }),
  }),
)

const moderate = LanguageModel.generateText({ prompt }).pipe(
  PolarMetering.unmetered,
)

const handler = Effect.all([summarize, chat, moderate]).pipe(
  PolarMetering.withCustomer({ external_customer_id: 'user_123' }),
)
```

`withCustomer()`, `withEvent()` and `unmetered` all take an `Effect` or a `Stream`, and an inner `withCustomer()` or `withEvent()` overrides an outer one. Leave `eventName` off `PolarMetering.layer({ polar })` to make metering opt-in so only calls inside `withEvent()` are ingested. `cost` and `metadata` (on the layer or `withEvent()`) work like `cost()` and the second argument of `ingest()`. Passing `cost` or `metadata` to `withEvent()` replaces the layer's instead of merging, while anything omitted falls back to the layer.

With `streamText`, wrap the `Stream` itself rather than the effect that runs it. Streams only report usage at the end, so a stream that's interrupted or read only partly (`Stream.take`, client disconnect) isn't ingested. Neither is a `generateText` call that fails after the response arrives, such as when a tool handler fails. The provider still bills those tokens.

`model` is the model that served the response (the fallback model when Anthropic falls back) and `vendor` is the provider name from Effect AI. Because `@effect/ai-openai-compat` reports `openai` for every host, pass `vendor` on the layer to override it. Anthropic's 1-hour cache writes and thinking tokens are included automatically, and `@effect/ai-openrouter` picks up the cost OpenRouter reports.

The layer calls `polar.flush()` when its scope closes. With a `ManagedRuntime` that outlives each request (as in a serverless function), run `PolarMetering.flush` after each request, such as `after(() => runtime.runPromise(PolarMetering.flush))`. Unlike `polar.flush()`, it waits for the request's events to be queued first. See [`examples/llm/effect.ts`](./examples/llm/effect.ts). If your app already has a `Telemetry.CurrentSpanTransformer`, provide it to `PolarMetering.layer()` with `Layer.provide` so yours runs first and then Polar's. Providing another transformer anywhere else replaces Polar's and nothing is ingested.

#### Ingestion Payload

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

### S3 Strategy

Wrap the official AWS S3 client to ingest the bytes of every upload.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk @aws-sdk/client-s3
```

```typescript
import { PutObjectCommand, S3Client } from '@aws-sdk/client-s3'
import { Ingestion } from '@polar-sh/ingestion'
import { S3Strategy } from '@polar-sh/ingestion/strategies/S3'
import { after } from 'next/server'
import { polar } from './polar'

const s3Ingestion = Ingestion(polar)
  .strategy(new S3Strategy(new S3Client({ region: process.env.AWS_REGION })))
  .ingest('file_uploaded')

export async function POST(req: Request) {
  const s3 = s3Ingestion.client({ external_customer_id: 'user_123' })

  await s3.send(
    new PutObjectCommand({
      Bucket: process.env.AWS_BUCKET_NAME,
      Key: crypto.randomUUID(),
      Body: new Uint8Array(await req.arrayBuffer()),
      ContentType:
        req.headers.get('content-type') ?? 'application/octet-stream',
    }),
  )

  after(() => polar.flush())

  return Response.json({})
}
```

#### Ingestion Payload

```json
{
  "name": "file_uploaded",
  "external_customer_id": "user_123",
  "metadata": {
    "bytes": 100,
    "bucket": "my-bucket",
    "key": "my-key",
    "contentType": "application/json",
    "strategy": "S3"
  }
}
```

### Stream Strategy

Pipe a stream through a meter to ingest the bytes that pass through it. It works with `fetch` and `Response` bodies on Node, Bun, Deno and Cloudflare Workers.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk
```

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { StreamStrategy } from '@polar-sh/ingestion/strategies/Stream'
import { after } from 'next/server'
import { polar } from './polar'

const streamIngestion = Ingestion(polar)
  .strategy(new StreamStrategy())
  .ingest('video_streamed')

export async function GET() {
  const video = await fetch('https://storage.example.com/video.mp4')

  if (!video.ok || !video.body) {
    await video.body?.cancel()
    return new Response(null, { status: 502 })
  }

  const meter = streamIngestion.client({ external_customer_id: 'user_123' })

  // The event is ingested when the stream ends, which is after this function returns
  after(() => meter.done.then(() => polar.flush()))

  return new Response(video.body.pipeThrough(meter), {
    headers: { 'Content-Type': 'video/mp4' },
  })
}
```

Each stream sends one event when it ends, also when it is cut short. A stream with no bytes sends nothing. Call `client()` for each stream.

`meter.done` resolves once the event has been handed to Polar. On Cloudflare Workers, pass it to `ctx.waitUntil()` and use a compatibility date of `2025-01-01` or later.

For a Node stream, pass the meter to `pipeline()`. A chain of `.pipe()` calls doesn't notice a client disconnect.

```typescript
import { createReadStream } from 'node:fs'
import { pipeline } from 'node:stream/promises'

await pipeline(createReadStream('./video.mp4'), meter, res)
```

#### Ingestion Payload

```json
{
  "name": "video_streamed",
  "external_customer_id": "user_123",
  "metadata": {
    "bytes": 100,
    "strategy": "Stream"
  }
}
```

### OpenTelemetry

`PolarTraceExporter` ingests the spans you already record. Only spans with a `customerId` or `externalCustomerId` attribute are ingested. See [`examples/opentelemetry.ts`](./examples/opentelemetry.ts).

```typescript
import { SimpleSpanProcessor } from '@opentelemetry/sdk-trace-base'
import { NodeTracerProvider } from '@opentelemetry/sdk-trace-node'
import { PolarTraceExporter } from '@polar-sh/ingestion'
import { polar } from './polar'

const provider = new NodeTracerProvider({
  spanProcessors: [new SimpleSpanProcessor(new PolarTraceExporter(polar))],
})
provider.register()
```

## With an access token

You can also pass an access token to `Ingestion()` and `PolarTraceExporter` instead of the client. This sends every event in its own request, right when it happens.

```typescript
const llmIngestion = Ingestion({ accessToken: process.env.POLAR_ACCESS_TOKEN })
  .strategy(new LLMStrategy(openai('gpt-4o')))
  .ingest('ai_usage')
```

To switch, create the client and pass `polar` instead. The rest of your code stays the same.
