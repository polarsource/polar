---
'@polar-sh/config': minor
---

A config's type now records its events (with the metadata each takes), products (billing and deprecation), benefits, meters and custom fields. Read them with `RefsOf<typeof config>` and `RefKey`, so a client can accept only your config's keys where the API takes an external ID.
