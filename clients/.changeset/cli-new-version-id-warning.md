---
'@polar-sh/cli': patch
---

`polar config validate` and `polar config draft` now warn when publishing would give an existing product, benefit or meter a new ID, which happens whenever one of its fields changes. The warning shows the current ID, says what breaks in code that stores it, and suggests referring to the entry by its external ID instead. Under `--json` it is an issue with severity `warning` and code `new_version_id`.
