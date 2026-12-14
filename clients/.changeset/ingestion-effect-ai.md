---
'@polar-sh/ingestion': minor
---

Add Effect AI metering via `@polar-sh/ingestion/effect` (requires `effect` 4.2 or later).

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
