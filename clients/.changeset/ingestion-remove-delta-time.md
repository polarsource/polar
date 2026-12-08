---
'@polar-sh/ingestion': major
---

Removes the DeltaTime strategy and the `@polar-sh/ingestion/strategies/DeltaTime` entry point. To meter elapsed time, measure it yourself and send it with `polar.track()`, or with `Ingestion(polar).ingest([...])`.
