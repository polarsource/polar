---
'@polar-sh/cli': patch
---

Make the hint for a `polar.config.ts` that fails to load accurate. It no longer tells you to install a path alias, names the project's package manager instead of always npm, says when an installed package does not export the imported subpath, names the dependency whose own import is missing, and says that Yarn Plug'n'Play is not supported.
