---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost OpenRouter reports for each call to the event, so it shows up in Cost Insights without a `cost()` resolver. This works with an OpenAI client pointed at OpenRouter, and with `@openrouter/ai-sdk-provider` on AI SDK 6 and later. AI SDK 5 still needs `cost()`. A `cost()` resolver still takes precedence.

With your own provider key (BYOK), the cost includes the provider's charge as well as OpenRouter's fee.
