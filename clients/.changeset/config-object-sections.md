---
'@polar-sh/config': patch
'@polar-sh/cli': patch
---

`defineConfig` sections (`meters`, `benefits`, `customFields` and `products`) now take only an object keyed by ID. The `[key, definition]` tuple form is removed. `generateConfig` always writes objects, and fails when two entries in a section have the same key.
