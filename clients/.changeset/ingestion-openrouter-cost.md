---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost OpenRouter reports for each call to the event, so it shows up in Cost Insights without a `cost()` resolver. This works with `@openrouter/ai-sdk-provider` and with an OpenAI client pointed at OpenRouter. A `cost()` resolver still takes precedence.

With your own provider key (BYOK), the cost includes the provider's charge as well as OpenRouter's fee. On AI SDK 5 it's only OpenRouter's fee, so use `cost()` there.
