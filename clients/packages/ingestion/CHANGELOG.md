# @polar-sh/ingestion

## 1.3.0

### Minor Changes

- e1ac7e5: Add Effect AI metering via `@polar-sh/ingestion/effect` (requires `effect` 4.2 or later).
  
  Provide `PolarMetering.layer()` next to your model layer to meter `LanguageModel` calls (`generateText`, `generateObject`, `streamText` and `Chat`) across any `@effect/ai-*` provider, with the same event shape as the LLM Strategy. A call is only sent when it has both a customer and an event name. Tag effects or streams with `PolarMetering.withCustomer()`, set or override the event per call with `PolarMetering.withEvent()` (leaving `eventName` off the layer makes metering opt-in), or skip a call with `PolarMetering.unmetered`.
  
  ```typescript
  import { OpenAiLanguageModel } from '@effect/ai-openai'
  import { PolarMetering } from '@polar-sh/ingestion/effect'
  import { createPolar } from '@polar-sh/sdk/2026-10'
  import { Layer } from 'effect'
  import { LanguageModel } from 'effect/ai'
  
  const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })
  
  const AppLive = Layer.mergeAll(
    OpenAiLanguageModel.model('gpt-5'),
    PolarMetering.layer({ polar, eventName: 'ai_usage' }),
  )
  
  const chat = LanguageModel.generateText({ prompt: 'Hello' }).pipe(
    PolarMetering.withEvent('ai_chat'), // optional: overrides the layer's eventName
    PolarMetering.withCustomer({ external_customer_id: 'user_123' }),
  )
  ```

## 1.2.0

### Minor Changes

- 5e5cbc0: The LLM strategy now adds the cost [Router](https://docs.router.com/) reports to the event as `_cost`, so you don't need `cost()`. This works with an OpenAI client or an `@ai-sdk/openai` model (AI SDK 6 and later) pointed at Router's Responses API. Router reports the provider's list price even when you use your own provider key. `cost()` still takes precedence if you set it.
- 45251af: The LLM strategy now adds the cost a TanStack AI adapter reports, like `@tanstack/ai-openrouter`, to the event as `_cost`, so you don't need `cost()`. This matches what it already does for AI SDK models on the Vercel AI Gateway or OpenRouter. With your own provider key (BYOK), the cost includes what the provider charged, and the event has no cost when the adapter doesn't report it. `cost()` still takes precedence if you set it.

### Patch Changes

- edaea35: A `cost()` result Polar would reject no longer drops the usage event: it's rounded to 12 decimals with currency `usd`, or left out.

## 1.1.0

### Minor Changes

- 42a71e0: `client()` on every strategy now takes a member too. When the customer is a team, pass `external_member_id` with `external_customer_id`, or `member_id` with `customer_id`, and the usage is attributed to that member.

  Customers and events are snake_case only, the way the Polar API and `@polar-sh/sdk` take them. `client({ customerId })` and `client({ externalCustomerId })` are gone, and so are the camelCase event keys `ingest()` used to accept with an access token (`customerId`, `externalCustomerId`, `memberId`, `externalMemberId`, `externalId`, `parentId`, `organizationId`). Rename them to `customer_id`, `external_customer_id` and so on. The `IngestionCamelCaseEvent` type is removed.

  `client()` now takes the SDK's own `ActorInput`, so the object you pass to `polar.actor()` works here too. It also takes the actor `polar.actor()` returns. This needs `@polar-sh/sdk` 1.4.0 or later, also when you pass an access token. The `IngestionStrategyCustomer` and `IngestionStrategyExternalCustomer` types are removed, use `IngestionCustomer`, or `ActorInput` from the SDK, instead.

  The OpenTelemetry span attributes `customerId` and `externalCustomerId` have not changed.

- fb3206e: The Stream strategy now gives you a meter that you pipe a stream through. It is built on web streams, so it works with `fetch` and `Response` bodies on Node, Bun, Deno and Cloudflare Workers. Set it up once and call `client()` for each stream.

  ```typescript
  const streamIngestion = Ingestion(polar)
    .strategy(new StreamStrategy())
    .ingest("video_streamed");

  export async function GET() {
    const video = await fetch("https://storage.example.com/video.mp4");

    if (!video.ok || !video.body) {
      await video.body?.cancel();
      return new Response(null, { status: 502 });
    }

    const meter = streamIngestion.client({ external_customer_id: "user_123" });

    after(() => meter.done.then(() => polar.flush()));

    return new Response(video.body.pipeThrough(meter), {
      headers: { "Content-Type": "video/mp4" },
    });
  }
  ```

  This is a breaking change: `new StreamStrategy(stream)` now throws. Pipe the stream through `client()` instead. For a Node stream, use `pipeline(source, meter, destination)`.

  What gets ingested also changed:

  - A stream that is cut short, because the client disconnected or the source failed, now sends the bytes that passed through until then. It used to send nothing.
  - Writing to the stream is counted. A Node `Writable` used to send nothing.
  - A stream that carried no bytes sends no event. It used to send `bytes: 0`.

  `meter.done` resolves once the stream has ended and its event has been handed to Polar. Use it with `after()` or `ctx.waitUntil()`.

  On Cloudflare Workers, use a compatibility date of `2025-01-01` or later. With an older date the whole stream is counted when the client disconnects.

## 1.0.0

### Major Changes

- e3835e6: The LLM strategy sends token usage only in `_llm`, and no longer sends `cached_input_tokens`. Move meters on the top-level `inputTokens`, `cachedInputTokens`, `outputTokens`, `totalTokens`, `vendor` or `model` to their `_llm` fields, and meters on `_llm.cached_input_tokens` to `_llm.cache_read_input_tokens`. `cost()` and `ingest()` callbacks read the usage from `ctx._llm`.
- a8fb986: Removes the DeltaTime strategy and the `@polar-sh/ingestion/strategies/DeltaTime` entry point. To meter elapsed time, measure it yourself and send it with `polar.track()`, or with `Ingestion(polar).ingest([...])`.

### Minor Changes

- 9316945: The LLM strategy now breaks token usage down inside `_llm`, so you can meter cached and reasoning tokens separately: `uncached_input_tokens`, `cache_read_input_tokens`, `cache_write_input_tokens`, `cache_write_1h_input_tokens` and `reasoning_output_tokens`. Counts the provider doesn't report are left out.
- c2a7d16: The LLM strategy now adds the cost OpenRouter reports for each call to the event, so it shows up in Cost Insights without a `cost()` resolver. This works with an OpenAI client pointed at OpenRouter, and with `@openrouter/ai-sdk-provider` on AI SDK 6 and later. AI SDK 5 still needs `cost()`. A `cost()` resolver still takes precedence.

  With your own provider key (BYOK), the cost includes the provider's charge as well as OpenRouter's fee.

## 0.6.0

### Minor Changes

- fc0bf00: The LLM strategy now adds the cost of each call to the event when the model comes from the Vercel AI Gateway, so it shows up in Cost Insights without a `cost()` resolver.

  ```typescript
  import { gateway } from "ai";

  const llmIngestion = Ingestion(polar)
    .strategy(new LLMStrategy(gateway("openai/gpt-4o")))
    .ingest("ai_usage");
  ```

  The cost is what the gateway charged for the call. This needs an AI SDK model. An OpenAI or Anthropic client pointed at the gateway still needs `cost()`. If you already use the gateway without `cost()`, your events now carry `_cost`. A `cost()` resolver still takes precedence.

  The gateway charges nothing for a call made with your own provider key, so those events have no cost unless you set `cost()`.

### Patch Changes

- edd7aa5: `@polar-sh/ingestion` no longer installs OpenTelemetry. `PolarTraceExporter` still works with the OpenTelemetry SDK you already have, and apps that don't use the exporter no longer get OpenTelemetry packages in their install.
- 5e02270: Works with `@polar-sh/sdk` 1.4.0, which moved event delivery from `polar.metering()` onto the client. Pass the client itself to `Ingestion()` and `PolarTraceExporter`, and flush it where you flushed the metering helper.

  ```typescript
  import { Ingestion } from "@polar-sh/ingestion";
  import { createPolar } from "@polar-sh/sdk/2026-10";

  const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! });

  const ingestion = Ingestion(polar);

  await polar.flush();
  ```

  Passing the client needs `@polar-sh/sdk` 1.4.0 or later. Code that passes `{ accessToken }` keeps working on every SDK version from 1.3.1.

## 0.5.0

### Minor Changes

- 62f89be: First release from the Polar monorepo. You can now pass `polar.metering()` from `@polar-sh/sdk` to `Ingestion()` and `PolarTraceExporter`, so events are buffered and sent in batches. The LLM strategy also accepts AI SDK 6 and 7, TanStack AI adapters, and OpenAI and Anthropic clients.

  ```typescript
  import { Ingestion } from "@polar-sh/ingestion";
  import { createPolar } from "@polar-sh/sdk/2026-10";

  const metering = createPolar({
    accessToken: process.env.POLAR_ACCESS_TOKEN!,
  }).metering();

  const ingestion = Ingestion(metering);
  ```

  To upgrade, use Node 24 or later and install `@polar-sh/sdk` 1.3.1 or later next to this package. It's now a peer dependency, where 0.4 bundled `@polar-sh/sdk` 0.41. Code that passes `{ accessToken }` to `Ingestion()` keeps working without changes.

  `@aws-sdk/client-s3` is now an optional peer dependency, so you only need to install it if you use the S3 strategy.

  The S3 strategy now counts each upload once. Before, calling `client()` more than once on the same strategy counted every upload once per call, so S3 usage can drop after you upgrade.

  The Stream strategy no longer reads the stream for you. The event is sent when the stream ends, so your code has to read it to the end.

  A failed ingest is now logged instead of crashing the process with an unhandled rejection, and `ingest()` rejects on a malformed event instead of throwing.
