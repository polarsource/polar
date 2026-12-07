---
'@polar-sh/ingestion': major
---

The LLM strategy sends token usage only in `_llm`, and no longer sends `cached_input_tokens`. Move meters on the top-level `inputTokens`, `cachedInputTokens`, `outputTokens`, `totalTokens`, `vendor` or `model` to their `_llm` fields, and meters on `_llm.cached_input_tokens` to `_llm.cache_read_input_tokens`. `cost()` and `ingest()` callbacks read the usage from `ctx._llm`.
