---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost [Router](https://docs.router.com/) reports to the event as `_cost`, so you don't need `cost()`. This works with an OpenAI client or an `@ai-sdk/openai` model (AI SDK 6 and later) pointed at Router's Responses API. Router reports the provider's list price even when you use your own provider key. `cost()` still takes precedence if you set it.
