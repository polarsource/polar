---
'@polar-sh/cli': patch
---

`polar config validate --json` and `polar config draft --json` now include a warning with code `new_version_id` for each existing product, benefit or meter that publishing would give a new ID, which happens whenever one of its fields changes. It gives the current ID, the change that causes the new ID (`cause` and `location`) and the advice to refer to the entry by its external ID instead. The human output is unchanged.
