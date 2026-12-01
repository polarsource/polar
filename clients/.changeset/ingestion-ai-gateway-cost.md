---
'@polar-sh/ingestion': minor
---

The LLM strategy now adds the cost of each call to the event when the model comes from the Vercel AI Gateway, so it shows up in Cost Insights without a `cost()` resolver.

```typescript
import { gateway } from 'ai'

const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(gateway('openai/gpt-4o')))
  .ingest('ai_usage')
```

The cost is what the gateway charged for the call. This needs an AI SDK model. An OpenAI or Anthropic client pointed at the gateway still needs `cost()`. If you already use the gateway without `cost()`, your events now carry `_cost`. A `cost()` resolver still takes precedence.

The gateway charges nothing for a call made with your own provider key, so those events have no cost unless you set `cost()`.
