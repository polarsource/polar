---
'@polar-sh/config': patch
---

Custom fields round-trip through `polar config init` and `polar config reset` without changes. A checkbox keeps its placeholder, with `.placeholder()` now on every field type, and `date().min()` and `.max()` also take an exact UTC time like `'2026-12-31T23:59:59Z'`, so bounds that aren't at midnight are kept. A product asking for the same custom field twice, or a config with more than 100 custom fields, is now an error before it reaches Polar.
