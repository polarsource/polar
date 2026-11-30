---
'@polar-sh/cli': patch
---

`polar config init` now keeps a config file that is already there. When the organization has no products, meters, benefits or custom fields yet, it turns config on and saves the file as the draft catalog, so you can reuse your sandbox `polar.config.ts` for production and run `polar config publish` when you are ready. When the organization already has some, or config is already on, it stops without changing anything. The `--json` output of `validate`, `draft` and `publish` now includes the organization.
