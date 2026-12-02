---
'@polar-sh/ingestion': minor
---

The LLM strategy now breaks token usage down inside `_llm`, so you can price cached and reasoning tokens apart from the rest:

- `uncached_input_tokens`: input tokens neither read from nor written to the prompt cache.
- `cache_read_input_tokens`: input tokens read from the cache. Replaces `cached_input_tokens`, which is kept for existing meters. They match when the provider reports cache reads; otherwise `cached_input_tokens` is 0 and `cache_read_input_tokens` is left out.
- `cache_write_input_tokens`: input tokens written to the cache.
- `cache_write_1h_input_tokens`: the part of `cache_write_input_tokens` written with a 1-hour retention.
- `reasoning_output_tokens`: the part of `output_tokens` spent on reasoning.

`input_tokens` is uncached + cache read + cache write. A count the provider doesn't report is left out rather than sent as 0. `uncached_input_tokens` is always sent. Cache writes come from Anthropic, OpenAI, AI SDK 6 and later, and TanStack AI. The 1-hour part comes from Anthropic and TanStack AI only.

A `.cost()` resolver reads them in camelCase from `ctx._llm` (`ctx._llm.cacheReadInputTokens`, ...). The top-level metadata keys and the existing `_llm` fields don't change, so existing meters keep their values.
