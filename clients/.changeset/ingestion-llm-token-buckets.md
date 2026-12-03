---
'@polar-sh/ingestion': minor
---

The LLM strategy now breaks token usage down inside `_llm`, so you can meter cached and reasoning tokens separately: `uncached_input_tokens`, `cache_read_input_tokens`, `cache_write_input_tokens`, `cache_write_1h_input_tokens` and `reasoning_output_tokens`. Counts the provider doesn't report are left out. Existing fields don't change, so current meters keep their values. Use `cache_read_input_tokens` instead of `cached_input_tokens` in new meters.
