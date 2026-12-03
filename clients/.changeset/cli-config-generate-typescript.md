---
'@polar-sh/cli': minor
---

`polar config generate --language ts` writes a `polar-env.d.ts` that registers `polar.config.ts` with `@polar-sh/sdk`, so every `createPolar()` in the project only accepts the product, meter, benefit and event keys the config declares. `polar config init` writes it next to a TypeScript config.
