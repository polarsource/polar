---
'@polar-sh/cli': patch
---

Fix the installed CLI failing to load a `polar.config.ts` that imports a package. Commands reading a TypeScript config failed with "It imports @polar-sh/config, which is not installed" even when the package was installed. Imports through the path aliases of the project's `tsconfig.json` now resolve too.
