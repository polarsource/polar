---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost a TanStack AI adapter reports, like `@tanstack/ai-openrouter`, to the event as `_cost`, so you don't need `cost()`. This matches what it already does for AI SDK models on the Vercel AI Gateway or OpenRouter. With your own provider key (BYOK), the cost includes what the provider charged, and the event has no cost when the adapter doesn't report it. `cost()` still takes precedence if you set it.
