---
'@polar-sh/cli': patch
---

`polar auth login` now asks for the `catalogs:read` and `catalogs:write` scopes, which `polar config publish` needs. If publishing fails with a missing scope, run `polar auth login` again. In CI, give the organization access token the `catalogs:write` scope alongside the scopes your config already needs, for example with `polar auth token --scope catalogs:write --scope products:write`.
