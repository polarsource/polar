---
'@polar-sh/config': patch
---

A config now exposes its event schemas, so `@polar-sh/sdk` runs them on tracked metadata. Catalog references type an event's metadata by its schema's input alone, rather than accepting its output as well.
