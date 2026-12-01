---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost OpenRouter reports for each call to the event as `_cost`, so it shows up in Cost Insights without a `cost()` resolver. This works with an AI SDK model from `@openrouter/ai-sdk-provider` and with an OpenAI client pointed at OpenRouter.

```typescript
import { createOpenRouter } from '@openrouter/ai-sdk-provider'

const openrouter = createOpenRouter({ apiKey: process.env.OPENROUTER_API_KEY })

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(openrouter('openai/gpt-4o')))
  .ingest('ai_usage')
```

With your own provider key (BYOK), OpenRouter's cost is only its fee, so the strategy adds the upstream cost OpenRouter reports for the model. If OpenRouter reports no upstream cost, the event has no `_cost`. On AI SDK 5, `@openrouter/ai-sdk-provider` doesn't say whether a call used your own key, so a BYOK call there records only OpenRouter's fee. Use `cost()` in that case.

An OpenAI client pointed at another host that reports `cost` in the same usage fields gets its cost too. The Vercel AI Gateway cost takes precedence, and a `cost()` resolver still overrides both.
