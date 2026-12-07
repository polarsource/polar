---
'@polar-sh/config': patch
---

A config now exposes its event schemas, so `@polar-sh/sdk` validates event metadata against them in `track()` and `events.ingest()`.

`withTokens()` now also takes the `_llm` token breakdowns the API accepts, like `cache_read_input_tokens` and `reasoning_output_tokens`.
