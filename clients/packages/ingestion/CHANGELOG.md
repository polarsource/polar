# @polar-sh/ingestion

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
