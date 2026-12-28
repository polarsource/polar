# @polar-sh/cli

## 3.8.1

### Patch Changes

- 89fe7be: Update `@polar-sh/sdk` to version 1.9.0.

## 3.8.0

### Minor Changes

- fae110b: Add `polar docs search <query>` and `polar docs read <page|url>` to search the Polar docs and read a page as markdown from the CLI.

## 3.7.0

### Minor Changes

- dc3bb73: `polar config init` says what it left on Polar. Its summary has a `Live` row, and `--json` has `enabled`, which is `true` next to `already_enabled`, and `live`, the live catalog version or `null` when nothing is published.

### Patch Changes

- d2eeedb: `polar config validate` and `polar config draft` show both sides of a metered price change in the same unit, such as `$20 per 1,000 → $0.20 per 1,000`. Before, each side picked its own unit, so `$0.02 → $0.20 per 1,000` read like a price increase. A price per unit also reads `$0.02 per unit` instead of `$0.02 per units`.
- 0da8960: A TypeScript config that names an unknown meter, benefit or custom field now fails with the line and column of that name, and suggests the closest valid one when `@polar-sh/config` provides them.
- Updated dependencies [0da8960]
  - @polar-sh/config@1.0.1

## 3.6.0

### Minor Changes

- 9498da5: `polar config init` writes a `$schema` line at the top of a new `polar.config.json`, so editors autocomplete its fields and flag mistakes as you type. The URL names the API version the file is written for, and the CLI sends it as the `Polar-Version` header, so the file keeps meaning the same when Polar's current API version changes. Add `"$schema": "https://api.polar.sh/v1/config/schema?version=2027-01"` to an existing file to get the same.
- 48c9c73: `polar config` commands show license key benefits with their prefix, expiry, activation limit and usage limit, and a changed license key shows one line per changed option.
- 7a74e4b: Add `polar config migrate` to move subscriptions on older catalog versions to the live catalog. It starts the migration and returns, and `polar config migrations` shows how far it is. `polar config publish` points to it when subscriptions are left behind.
- d4ec262: `polar config publish --name "BFCM"` names the catalog version as it is published, like `polar config draft --name` does when saving the draft.
- c3ba1af: `polar config types` also covers the config's custom fields. The file gains their slugs, as `CustomFields` and `CustomFieldSlug`, and a `custom_field_data()` function that builds the answers with one argument per field, typed by the field's type. Run the command again to update a file an earlier version wrote.
- c3ba1af: `polar config generate` is now `polar config types`, so it is harder to confuse with `polar config init`. The flags are unchanged, and files the old command wrote are still recognized and updated in place.
- 5b5c2cb: `polar update` only updates the CLI again. Pass `--plugins` to also update the Polar plugins and skills already set up in your coding agents.

### Patch Changes

- 7e2b11c: `polar config` commands show the API's reason when it refuses a request, instead of a generic access error.
- 12aa882: `polar update` no longer ends with a summary that repeats the rows above it. When a coding agent's plugin or skills were updated, it shows a "Next" section telling you to restart the agent.
- 865be42: `polar update` no longer prints the "new version available" notice, which could name an older version than the one being installed.
- fdfc905: `defineConfig` sections (`meters`, `benefits`, `customFields` and `products`) now take only an object keyed by ID. The `[key, definition]` tuple form is removed. `generateConfig` always writes objects, and fails when two entries in a section have the same key.
- d77f469: Update `@polar-sh/sdk` to version 1.4.0.
- 77e5b4c: Update `@polar-sh/sdk` to version 1.6.0.
- Updated dependencies [a9bcdd8]
- Updated dependencies [7c255ee]
- Updated dependencies [48c9c73]
- Updated dependencies [fdfc905]
- Updated dependencies [6e6d4fe]
  - @polar-sh/config@1.0.0

## 3.5.0

### Minor Changes

- 620d14e: `polar update` now also updates the Polar plugins and global skills that are already set up in your coding agents. It installs nothing new.

### Patch Changes

- dcb16b1: `polar auth login` now asks for the `catalogs:read` and `catalogs:write` scopes, which `polar config publish` needs. If publishing fails with a missing scope, run `polar auth login` again. In CI, give the organization access token the `catalogs:write` scope alongside the scopes your config already needs, for example with `polar auth token --scope catalogs:write --scope products:write`.
- 87122e8: `polar auth logout` no longer stops at the first session it cannot remove: it removes the others, then fails naming the one the OS keyring refused. Keyring errors now say which operation failed and include the keyring's own reason, instead of one generic "OS keyring unavailable or access denied" message.
- e92950c: Better error messages related to publishing permissions.
- 8a92cf0: The CLI now uses the stable `@polar-sh/sdk` 1.3.3 instead of the `1.0.3-alpha.4` prerelease.
- 2512a64: The "new version available" notice now appears after a command finishes instead of before it, and at most once a day.
- 8b66384: `polar update` shows its progress and result in the numbered boxes the other commands use: a version row with a spinner while it checks, downloads and installs, then a summary.
- Updated dependencies [c089add]
  - @polar-sh/config@0.0.4

## 3.4.4

### Patch Changes

- 85ce8d7: `polar config validate`, `draft` and the pull request comment count a deprecated meter, benefit or product as "to deprecate", apart from entries that were dropped from the file. Before, both were counted as "to remove", which read like a deletion.
- 581bb56: `polar config validate --json` and `polar config draft --json` now include a warning with code `new_version_id` for each existing product, benefit or meter that publishing would give a new ID, which happens whenever one of its fields changes. It gives the current ID, the change that causes the new ID (`cause` and `location`) and the advice to refer to the entry by its external ID instead. The human output is unchanged.
- 85ce8d7: After a login without a terminal, the hint now says to run `polar auth org <slug or id>` once to use an organization for every command, and that `--org` only overrides it for one command.
- 85ce8d7: `polar config validate --json` adds a `summary` to each entry: the same readable lines the terminal output shows, such as "prices (USD) $9 → $19", so a script no longer has to parse the boxed text for them.
- ce8f176: `polar config init` now keeps a config file that is already there. When the organization has no products, meters, benefits or custom fields yet, it turns config on and saves the file as the draft catalog, so you can reuse your sandbox `polar.config.ts` for production and run `polar config publish` when you are ready. When the organization already has some, or config is already on, it stops without changing anything. The `--json` output of `validate`, `draft` and `publish` now includes the organization.

## 3.4.3

### Patch Changes

- 80633a5: `polar agent setup` now updates the Polar plugin for Claude Code when a newer version is out, and says which version it moved to. `polar agent setup --status` shows when an update is available. The skills check now says what it found. The command has a new look: the Polar logo, one row per agent with its status, and a prompt to give your agent next.
- dcacf93: `polar agent setup` no longer fails when an agent is slow to list its plugins, which happened with Codex while it refreshed its plugin catalog. Setup carries on with the other agents and waits for the slow one only when you choose to set it up. When Codex is not signed in, setup says so and tells you to run `codex login`. A failed setup now also reports which step failed and why in the anonymous usage event.
- 17126e2: Report failed API requests accurately. A server error now shows its status and the server's message instead of blaming the network, a timeout says it timed out and after how long, and only a real connection failure asks you to check your connection, naming the host it couldn't reach. `--json` errors include the HTTP `status`, and `--log-level debug` logs the failed response to stderr.
- d40abd5: Fix the installed CLI failing to load a `polar.config.ts` that imports a package. Commands reading a TypeScript config failed with "It imports @polar-sh/config, which is not installed" even when the package was installed. Imports through the path aliases of the project's `tsconfig.json` now resolve too.
- d40abd5: Make the hint for a `polar.config.ts` that fails to load accurate. It no longer tells you to install a path alias, names the project's package manager instead of always npm, says when an installed package does not export the imported subpath, names the dependency whose own import is missing, and says that Yarn Plug'n'Play is not supported.
- 6171ab7: The boxed sections in `polar config` and `polar agent setup` output are now numbered in the order they appear, such as `01 / Preflight` and `02 / Summary`.
- Updated dependencies [4a0f24f]
- Updated dependencies [f6f684e]
  - @polar-sh/config@0.0.3

## 3.4.2

### Patch Changes

- 66d44c7: Internal cleanup of how commands are registered.
- 6c3731c: Some commands now add a short summary of the run to the anonymous usage event, such as how it ended and the codes of any issues found. Organization names are no longer included in reported error messages.
- ff42747: Fix a misleading hint shown when a config file can't be written.
- 86532ac: A setting left out of `settings` is now set to its default, the value a new organization gets, instead of keeping its current value. `polar config init` and `polar config reset` only write settings that differ from their default, and write an empty `settings` when none do, so apply still resets every setting to its default.
- cd680ef: Add `settings.subscriptions` to the config: `allowMultipleSubscriptions`, `prorationBehavior`, `benefitRevocationGracePeriod` and `preventTrialAbuse`. `benefitRevocationGracePeriod` takes the dashboard's options, like `'immediately'` or `'7 days'`. `polar config init` and `polar config reset` could not write a TypeScript config for an organization that has these settings.
- Updated dependencies [86532ac]
- Updated dependencies [c295c57]
- Updated dependencies [cd680ef]
  - @polar-sh/config@0.0.2

## 3.4.1

### Patch Changes

- 6e47c4a: `polar agent setup` now checks the Polar skills in `.agents/skills` and `~/.agents/skills` before asking what to set up, and preselects any that are out of date, so running it again updates them.
- 7a074d2: `polar config` no longer handles a `webhooks` section, and no longer asks for the `webhooks` scopes when a config declares one. Webhook endpoints are managed from the dashboard or the API.
- 24419ff: `polar config init` installs `@polar-sh/config` instead of `@polar-sh/polar`, and generated TypeScript configs import `defineConfig` and its helpers from `@polar-sh/config`.
- 384dfae: The install script now installs `polar` to `~/.polar/bin`. If `polar update` asks you to, run the install script again to move to the new location.
- Updated dependencies [24419ff]
  - @polar-sh/config@0.0.1

## 3.4.0

### Minor Changes

- eb975dc: Accept `--org` on `polar auth token`, so a token that can see several organizations can pick the one to create an access token for.

### Patch Changes

- a8698e4: Document token authentication in the help. `polar --help` and `polar auth --help` list `POLAR_ACCESS_TOKEN` and `POLAR_ENVIRONMENT` in a new ENVIRONMENT section, `polar auth token` explains that it gives your app its own organization access token approved by a human in the browser, and "Not logged in" messages mention setting `POLAR_ACCESS_TOKEN`.
- 5be63f5: `polar auth token` now says which organization and environment the token was created for, and explains how to use a sandbox token with the SDK.
- 273d629: `polar config validate` now says what it compares against. The Catalog row shows the live catalog (`v3 (live) → v4 (draft)`, or `no live catalog → v1 (draft)`). When an unpublished draft exists, validate says whether it already has the file's changes. It then suggests `polar config publish`, `polar config draft` before publishing, or `polar config draft` to discard a draft the file no longer matches. Webhook changes are reported separately, because `polar config draft` makes them right away. `--json` adds `live` and `draft`. The draft's `drift` lists the changes the draft is missing. `--pr-comment` notes the draft too.

## 3.3.0

### Minor Changes

- 2f25731: Accept `--org` on every API command that acts on an organization, and let `polar auth org <id-or-slug>` set the active organization without the interactive picker.

### Patch Changes

- 139b067: Suggest the right command for common guesses such as `polar login` and `polar auth status`, accept `--fields items.id` on list commands, and accept a JSON or comma-separated list of IDs on repeatable flags.

## 3.2.0

### Minor Changes

- 26572db: Add `polar agent setup`, which detects Claude Code, Codex and Cursor and installs the Polar plugin, MCP servers and skills for each.

## 3.1.0

### Minor Changes

- d3ae634: `polar --help` lists every command, and `polar <command> --help` shows the flags of every command under it at once.

### Patch Changes

- 2e2c654: `benefits update`, `customers update`, `customers update_external`, `customers members update`, `customers members update_external` and `products update_benefits` ask for confirmation, or `--confirm` without a terminal.

## 3.0.0

### Major Changes

- dd16120: `polar listen` and `polar trigger` are now `polar webhook listen` and `polar webhook trigger`. Add `polar auth token` to create an organization access token through the dashboard. Add `--json` to every command and `--fields` to trim API command output. Destructive API commands ask for confirmation, or `--confirm` without a terminal.

### Patch Changes

- cc6f9f5: Mark `polar webhooks reset_webhook_endpoint_secret` as destructive so it requires user confirmation.

## 2.0.2

### Patch Changes

- 77b0d35: Fix `create` commands failing with organization access tokens when `--org` is passed. The CLI sent `organization_id` in the request body, which organization tokens reject; it now sends the organization only in the `Polar-Organization` header.
- 9d2f5c8: Require confirmation when resuming a paused subscription with the CLI, since resuming starts a new billing period and charges the customer immediately.
- 4155d8e: Update `@polar-sh/sdk` to version 1.0.2.

## 2.0.1

### Patch Changes

- 96ac1df: Support detecting and updating CLI installations managed by Vite+ (`vp`).

## 2.0.0

### Major Changes

- d107912: **API resources.** Manage your Polar data straight from the terminal: `polar customers`, `products`, `orders`, `subscriptions`, `checkouts`, `discounts`, `benefits`, `meters`, `webhooks` and more.

  **`polar trigger`.** Send test webhook events to your app.

  **`polar listen`.** Forward webhooks to a port (`polar listen 3000`) or a URL and see how your server responded to each event.

  **Auth.** `polar login` and `polar logout` are now `polar auth login` and `polar auth logout`. Use `polar auth whoami` to see who you're logged in as and `polar auth org` to switch organizations.

  **Agentic experience.** JSON output (by default for API resources, with `--json` everywhere else), no hanging prompts, and errors that tell an agent exactly what to fix.

  **Everything else.** Type `polar` to see your account and active org. Windows works without WSL.
