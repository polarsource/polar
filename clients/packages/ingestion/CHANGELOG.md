# @polar-sh/ingestion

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
