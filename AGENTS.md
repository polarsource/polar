# Polar

Open source payment infrastructure. Python/FastAPI backend in `server/`, Next.js and
pnpm/Turborepo frontend in `clients/`. Area guides: `server/polar/backoffice/AGENTS.md`,
`sdk/generator/AGENTS.md`. Conventions are enforced by `just lint` in `server/`
(`scripts/linters`) and `pnpm lint` in `clients/`; their messages explain each rule.
Cloud VMs (Claude Code on the web, Cursor Cloud): read `dev/CLOUD_AGENTS.md` first.

## Rules

- Do not create GitHub pull requests unless the user explicitly asks. A plain "open a PR"
  is `gh pr create`. Do not mark a PR ready for review unless told so.
- The repository is public: PR titles, descriptions and comments must not contain
  production numbers (customers, orders, organizations affected), PII or internal
  business data.
- Never edit `sdk/python/`, `sdk/typescript/` or `server/packages/sdk/`: the SDK release
  regenerates them and reverts your change. Edit `sdk/generator/` and regenerate.
- Do not change code unrelated to the task. No comments that restate the code.
- Accepted ADRs in `adr/` are binding. Before changing a load-bearing pattern, grep
  `adr/`; cite the id when code contradicts one. Propose a new ADR from
  `adr/template.md` for a significant decision none covers.
- Effect code (`clients/apps/mcp`, `clients/packages/{cli,polar,ingestion}`,
  `sdk/cli-commands`): don't write it from memory. Find the pattern in the installed
  `node_modules/effect` and in the Effect and opencode sources
  (`~/.local/share/effect-solutions/`, clone `effect-ts/effect` and `anomalyco/opencode`
  there if missing).
- Write a design document (Linear: "Design documents") only when Polar stores new data,
  changes login or permissions, adds a system, or adds a third-party tool that sees
  Polar data.

## Running things

- Prefix Python commands with `uv run`. From `server/`: `just test [path]`,
  `just lint-fix && just typecheck`.
- Pytest needs *a file* at `POLAR_EMAIL_RENDERER_BINARY_PATH`; build it with
  `uv run --directory server task emails`, or `touch` a stub when no test renders email.
- After adding a migration, refresh the test template:
  `POLAR_ENV=testing uv run task db_migrate` (from `server/`).
- After changing the API: `pnpm run generate` in `clients/packages/client`; after changing
  public endpoints or webhooks, `just openapi && just docs-openapi` in `sdk/generator/`
  and add new operations to `docs/docs.json`.
- Local UI: log in as `admin@polar.sh`, then `dev otp` prints the code. On errors, read
  `dev logs --errors --since 10m` before asking for a traceback. `dev snap` captures
  before/after screenshots; the customer portal needs `dev portal-urls --snap`.

## Temporary eMudhra CA mitigations — recheck December 10, 2026

On or after 2026-12-10, recheck the [upstream disclosure](https://emudhra.we-have-a-problem.com/)
and the certificate stores of our base images and runtimes. If upstream fixes cover every
path, remove the manual mitigations together: the `sed` root exclusions and `trust extract`
blocklists in Dockerfiles under `server/`, `docker/` and `infra/`, and the EC2 host
mitigations in `terraform/modules/` (e.g. `ec2_tailscale/tailscale-init.sh.tftpl`,
`planetscale_migration/user-data.sh`). Keep patched dependency versions and security
minimums, including Stripe Python 14.4.2 or later.

Before removing one, verify that without it every compromised test chain from the
disclosure is rejected and legitimate HTTPS still works, separately for build stages,
API/workers, Lambda, Node and EC2 hosts. If coverage is incomplete, keep the workarounds
and update this note with the gaps and a new review date. Update regression tests with any
cleanup, and delete this section once every workaround is gone.
