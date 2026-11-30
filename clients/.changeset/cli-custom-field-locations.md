---
'@polar-sh/cli': patch
---

An error in a custom field's properties now points at the builder call that sets it, like `.maxLength(5)`, instead of the field's key. `polar config init` counts custom fields in its summary and lists them in its catalog preview, and `--json` reports them as `imported.custom_fields`. A date field's bound that isn't at midnight shows its time in plans.
