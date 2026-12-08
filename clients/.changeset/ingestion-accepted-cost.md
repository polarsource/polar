---
'@polar-sh/ingestion': patch
---

A cost Polar would reject no longer drops the whole usage event. The `cost()` result is lowercased to `usd` and rounded to the 12 decimals Polar accepts, so the README's `totalTokens * 0.0005` no longer sends `0.0045000000000000005`. A cost Polar would still reject, such as another currency or 100,000 cents or more, is left off and the event is sent without it. A cost the AI Gateway or OpenRouter reports now keeps 12 decimals of cents instead of 10.
