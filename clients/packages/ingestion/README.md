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

### LLM Strategy

Wrap any LLM model from the `@ai-sdk/*` library, a TanStack AI text adapter, or an OpenAI or Anthropic client, to ingest the tokens used by every model call.

Works with AI SDK 5, 6 and 7, TanStack AI 1.x, the OpenAI SDK 7.x, and the Anthropic SDK 0.130 and later.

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
  .cost((ctx) => ({ amount: ctx.totalTokens * 0.0005, currency: 'usd' }))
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
  // The model is picked per call, and ctx.model is the dated name the API reports.
  // ctx.inputTokens includes the cached tokens, which OpenAI bills at a lower rate
  .cost((ctx) => {
    const price = prices[ctx.model]

    return {
      amount: price
        ? ((ctx.inputTokens - ctx.cachedInputTokens) * price.input +
            ctx.cachedInputTokens * price.cachedInput +
            ctx.outputTokens * price.output) /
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

Pass an `@anthropic-ai/sdk` client. `client()` returns a copy of it, and every Messages call made with that copy is ingested, streamed or not, including `messages.stream()`, `messages.parse()`, the tool runner and `beta.messages`. Anthropic reports cache reads and writes apart from the input tokens, so both are added to `inputTokens`, and cache reads are also reported as `cachedInputTokens`. Cache writes aren't reported on their own. Anthropic bills them above the input rate (1.25x for a 5-minute cache, 2x for a 1-hour cache), so the cost example below, which prices them as plain input tokens, comes out a little low when you use prompt caching. A streamed message is ingested when it finishes, so a stream you abort isn't. Token counting and message batches aren't ingested. The Bedrock and Vertex clients are untested.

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
  // The model is picked per call, and ctx.model is the name the API reports.
  // ctx.inputTokens includes the cached tokens, which Anthropic bills at a lower rate
  .cost((ctx) => {
    const price = prices[ctx.model]

    return {
      amount: price
        ? ((ctx.inputTokens - ctx.cachedInputTokens) * price.input +
            ctx.cachedInputTokens * price.cachedInput +
            ctx.outputTokens * price.output) /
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

#### Ingestion Payload

```json
{
  "name": "ai_usage",
  "external_customer_id": "user_123",
  "metadata": {
    "inputTokens": 100,
    "cachedInputTokens": 10,
    "outputTokens": 200,
    "totalTokens": 300,
    "vendor": "openai",
    "model": "gpt-4o-2024-08-06",
    "strategy": "LLM",
    "_cost": {
      "amount": 0.15,
      "currency": "usd"
    },
    "_llm": {
      "input_tokens": 100,
      "cached_input_tokens": 10,
      "output_tokens": 200,
      "total_tokens": 300,
      "vendor": "openai",
      "model": "gpt-4o-2024-08-06"
    }
  }
}
```

`_cost` is only sent when you set `cost()` or the Vercel AI Gateway reports a cost.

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

Pipe a stream through the strategy to ingest the bytes that pass through it. `client()` returns a meter built on web streams, so it works with `fetch` and `Response` bodies on Node, Bun, Deno and Cloudflare Workers.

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

Each stream sends one event when it ends. If the stream is cut short, because the client disconnected or the source failed, the event carries the bytes that passed through until then. That can be a little more than the client received, since some bytes are still in buffers on the way out. A stream that carried no bytes sends nothing. Each meter is for one stream, so call `client()` again for the next one.

`meter.done` resolves once the stream has ended and its event has been handed to Polar. On Cloudflare Workers, pass it to `ctx.waitUntil()`, and set a compatibility date of `2025-01-01` or later. With an older date a Worker keeps reading the stream after the client disconnects, so the whole stream is counted.

The meter has a writable side too. To count what you write instead of what you read, write to `meter.writable` and pipe `meter.readable` to the destination.

#### Node streams

Pass the same meter to a `pipeline()` as a step. Don't chain `.pipe()` calls: they don't notice when the client disconnects, so nothing is ingested for a download that was cut short.

```typescript
import { createReadStream } from 'node:fs'
import { pipeline } from 'node:stream/promises'

app.get('/video', async (req, res) => {
  const meter = streamIngestion.client({ external_customer_id: 'user_123' })

  await pipeline(createReadStream('./video.mp4'), meter, res)
})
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

### DeltaTime Strategy

Ingest how long a piece of code took to run. Bring your own clock.

```
pnpm add @polar-sh/ingestion @polar-sh/sdk
```

```typescript
import { setTimeout } from 'node:timers/promises'
import { Ingestion } from '@polar-sh/ingestion'
import { DeltaTimeStrategy } from '@polar-sh/ingestion/strategies/DeltaTime'
import { after } from 'next/server'
import { polar } from './polar'

const deltaTimeIngestion = Ingestion(polar)
  // Or Date.now(), or Number(process.hrtime.bigint())
  .strategy(new DeltaTimeStrategy(() => performance.now()))
  .ingest('execution_time')

export async function POST() {
  const start = deltaTimeIngestion.client({ external_customer_id: 'user_123' })

  const stop = start()
  await setTimeout(1000)
  // Ingests { deltaTime } for this customer
  const deltaTime = stop()

  after(() => polar.flush())

  return Response.json({ deltaTime })
}
```

#### Ingestion Payload

```json
{
  "name": "execution_time",
  "external_customer_id": "user_123",
  "metadata": {
    "deltaTime": 1000,
    "strategy": "DeltaTime"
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

You can also pass an access token to `Ingestion()` and `PolarTraceExporter` instead of the client. This works with `@polar-sh/sdk` 1.3.1 or later, but sends every event in its own request, right when it happens.

```typescript
const llmIngestion = Ingestion({ accessToken: process.env.POLAR_ACCESS_TOKEN })
  .strategy(new LLMStrategy(openai('gpt-4o')))
  .ingest('ai_usage')
```

To switch, create the client and pass `polar` instead. The rest of your code stays the same.
