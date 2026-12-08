---
'@polar-sh/ingestion': patch
---

A `cost()` result Polar would reject no longer drops the usage event: it's rounded to 12 decimals with currency `usd`, or left out.
