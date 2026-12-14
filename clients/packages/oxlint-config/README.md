# `@polar-sh/oxlint-config`

Shared Oxlint configurations for the clients monorepo.

## Effect rules

`oxlint-effect.json` enables the Effect rules from
[K-Mistele/anti-slop](https://github.com/K-Mistele/anti-slop), a fork of
[dmmulroy/anti-slop](https://github.com/dmmulroy/anti-slop) with more Effect
rules, for packages that use Effect. Extend it from the package's
`.oxlintrc.json`.

`anti-slop-effect/` is vendored from the fork's commit `82550e3`
(`src/effect/`, MIT, see its `LICENSE`) and reformatted with oxfmt. The fork
wraps the plugin in its `withModes` helper (`src/modes/`), which adds a
changed-lines-only mode; that is left out and the plugin is exported directly.
The project is meant to be copied and owned, so change the rules here.
`pnpm test` runs their tests.

`no-test-code-in-src` is off: it rejects test files under `src/`, and our
packages keep tests next to the code they test (the CLI and config enforce
that with their own `test-colocation` rules).
