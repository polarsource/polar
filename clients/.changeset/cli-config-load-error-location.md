---
'@polar-sh/cli': patch
---

A TypeScript config that names an unknown meter, benefit or custom field now fails with the line and column of that name, and suggests the closest valid one when `@polar-sh/config` provides them.
