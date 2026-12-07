---
'@polar-sh/config': patch
---

A config now exposes its event schemas, so `@polar-sh/sdk` validates event metadata against them in `track()` and `events.ingest()`.
