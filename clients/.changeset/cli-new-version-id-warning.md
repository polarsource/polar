---
'@polar-sh/cli': patch
---

`polar config validate` and `polar config draft` now warn when publishing would give an existing product, benefit or meter a new ID, which happens whenever one of its fields changes. The warning points at the change that causes it, such as the new price or the changed meter a benefit uses. It shows the current ID and suggests referring to the entry by its external ID instead. Under `--json` it is an issue with severity `warning`, code `new_version_id` and the reason in `cause`.
