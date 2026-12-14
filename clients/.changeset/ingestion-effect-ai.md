---
'@polar-sh/ingestion': minor
---

Meter Effect AI with `@polar-sh/ingestion/effect`. Provide `PolarMetering.layer({ polar, eventName })` next to your model and every `LanguageModel` call (`generateText`, `generateObject`, `streamText` and `Chat`, from any `@effect/ai-*` provider) is ingested with the same event shape as the LLM Strategy. Tag calls with `PolarMetering.withCustomer({ external_customer_id })` on an effect or a stream. Requires `effect` 4.2 or later.
