# `@polar-sh/oxlint-config`

Shared Oxlint configurations for the clients monorepo.

## Effect rules

`oxlint-effect.json` enables the Effect rules from
[anti-slop](https://github.com/dmmulroy/anti-slop) for packages that use Effect.
Extend it from the package's `.oxlintrc.json`.

`anti-slop-effect/` is vendored from upstream commit `63dbb09` (`src/effect/`,
MIT, see its `LICENSE`) and reformatted with oxfmt. The project is meant to be
copied and owned, so change the rules here. `pnpm test` runs their tests.
