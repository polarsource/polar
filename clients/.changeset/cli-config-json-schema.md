---
'@polar-sh/cli': minor
---

`polar config init` writes a `$schema` line at the top of a new `polar.config.json`, so editors autocomplete its fields and flag mistakes as you type. The URL names the API version the file is written for, and the CLI sends it as the `Polar-Version` header, so the file keeps meaning the same when Polar's current API version changes. Add `"$schema": "https://api.polar.sh/v1/config/schema?version=2027-01"` to an existing file to get the same.
