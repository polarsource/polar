---
'@polar-sh/ingestion': minor
---

The LLM strategy now breaks token usage into separate buckets, so you can price cached and reasoning tokens apart from the rest. Each event gets these top-level metadata keys:

- `cacheReadInputTokens`: input tokens read from the prompt cache. Same value as `cachedInputTokens`.
- `cacheWriteInputTokens`: input tokens written to the prompt cache.
- `cacheWrite1hInputTokens`: the part of `cacheWriteInputTokens` written with a 1-hour retention.
- `uncachedInputTokens`: input tokens neither read from nor written to the cache.
- `reasoningTokens`: the part of `outputTokens` spent on reasoning.

A count the provider doesn't report is 0. Cache writes come from Anthropic, OpenAI, AI SDK 6 and later, and TanStack AI. The 1-hour part comes from Anthropic and TanStack AI only.

`inputTokens`, `cachedInputTokens`, `outputTokens`, `totalTokens` and `_llm` don't change, so existing meters keep their values. `inputTokens` still includes cache reads and writes.
