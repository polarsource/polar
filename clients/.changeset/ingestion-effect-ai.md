---
'@polar-sh/ingestion': minor
---

Meter Effect AI with `@polar-sh/ingestion/effect`. Provide `PolarMetering.layer({ polar, eventName })` next to your model and every `LanguageModel` call (`generateText`, `generateObject`, `streamText` and `Chat`, from any `@effect/ai-*` provider) is ingested with the same event shape as the LLM Strategy. A call is ingested when it has a customer and an event name: set the customer with `PolarMetering.withCustomer({ external_customer_id })` at the request boundary, and the event per kind of call with `PolarMetering.withEvent(name, { metadata, cost })`, which overrides the layer's defaults. `eventName` on the layer is optional: without it, only calls inside `withEvent` are ingested. `PolarMetering.unmetered` leaves calls out. All three take an effect or a stream. Requires `effect` 4.2 or later.
