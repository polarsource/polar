---
'@polar-sh/cli': patch
---

`polar config validate` and `polar config draft` now say when publishing would give an existing product, benefit or meter a new ID, which happens whenever one of its fields changes. The human output adds one dim note under the changes. Under `--json`, each entry gets an issue with severity `warning` and code `new_version_id`, with the current ID, the advice to use its external ID, the reason in `cause` and the location of the change.
