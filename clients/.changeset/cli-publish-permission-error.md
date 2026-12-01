---
'@polar-sh/cli': patch
---

`polar config publish` now says when your role can't publish the catalog, and that an owner or admin of the organization has to publish it, instead of asking for a scope. When a token lacks a scope the API doesn't name, the hint lists both `products:write` and `catalogs:write`.
