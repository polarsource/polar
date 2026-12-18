# Cloud agent environments

Setup notes for agents running in Claude Code on the web and Cursor Cloud VMs. Local development
doesn't need any of this; see the root `AGENTS.md`.

## Claude Code on the web

`.claude/hooks/session-start.sh` runs as a `SessionStart` hook and prepares the container to
run tests and linters. It mirrors `.github/workflows/test_server.yaml` rather than `dev up`,
because `dev up` targets interactive local development: it curl-installs nvm, calls
`systemctl start docker`, prompts for GitHub/Stripe, and — worst for an agent — swallows a
failed email-renderer build, the artifact that blocks config import.

Many sessions never need the services, so the hook does not wait for them. It syncs the
Python environment, puts `dev` and `just` on `PATH` and returns in a few seconds. Backend
lint and typecheck work right away. Docker, PostgreSQL, Redis, MinIO, Tinybird, the test
template database and the frontend `pnpm install` start in the background and take about a
minute. **Before backend tests, frontend commands or starting the app, run:**

```bash
.claude/hooks/session-start.sh --wait
```

It blocks until the background part is done, prints what failed, and exits non-zero if
something did. It returns at once when everything is already up.

The hook is idempotent, skips work already done, and reports failed steps in its output rather than
aborting. It fires on session start and resume, not on every compaction. Read the script for
what it does; its log is `polar-session-start.log` in `$TMPDIR` (`/tmp` unless overridden), and
the Docker daemon's is `polar-dockerd.log` next to it. A rerun keeps the last run's log as
`polar-session-start.log.previous`.

The image's pnpm switches to the `packageManager` version without running its postinstall,
which leaves a shim turbo can't exec ("Exec format error" on a cache miss). The hook installs
that version's native binary under `~/.local/share/polar-pnpm/` and links it into
`~/.local/bin`, ahead of the image's pnpm on `PATH`.

It also starts Tinybird Local in the background, installs the `tb` CLI and writes the Tinybird
token to `server/.env`. Without the token, every Tinybird call from the API waits for its
timeout and dashboard pages take minutes to load. If this step fails, the hook says so in a
note and the Tinybird tests skip themselves.

Cloud containers have no IPv6, and ClickHouse inside Tinybird Local crash-loops without it. The
hook adds `.claude/hooks/tinybird-cloud.compose.yml`, which turns IPv6 off for ClickHouse Keeper.

Before the hook, the cloud environment runs its setup script. Its result is snapshotted and
reused by later sessions when it finishes in about five minutes. `.claude/cloud-setup.sh` is
the source of truth for that script. The environment does not read the file: after changing
it, an organization admin pastes it into claude.ai under Admin settings, Cloud environments,
`polar`, Edit, Setup script. It installs uv, Python, Node, pnpm and `just`, pulls the service
images (Tinybird included), and fills the uv cache, the pnpm store and the `pkg` cache, so the
hook installs without downloading. Keep its versions and image tags in step with the repo.

Deliberately excluded, none of it needed for tests or linters: `dev seed`, `dev start`/tmux,
Stripe keys or CLI, GitHub App setup, `dev docker`, and the web build. Redis is
replaced by `FakeAsyncRedis` in tests and Stripe objects are fakes.
`fonts-noto-cjk` is also left out — install it only if a PDF or invoice test fails on glyphs.

When running tests here: an unscoped `pnpm test` runs every turbo task at concurrency 10 on
4 CPUs. It has produced spurious `Test timed out in 5000ms` failures in `packages/checkout` and
`apps/web` that pass in isolation. If you see them, scope with `--filter` or pass
`--concurrency=2`.

The hook does not start the app. To look at a page, start the app detached, because
`dev start` attaches to tmux:

```bash
.claude/hooks/session-start.sh --wait
dev db migrate && dev seed
for service in api worker web; do
  setsid nohup dev "$service" >"/tmp/polar-$service.log" 2>&1 </dev/null &
done
```

The API answers on port 8000 and the web app on port 3000. The sign-in page is `/auth`; use
`dev otp` for the code. The first load of each page compiles it and takes a few seconds.

## Cursor Cloud specific instructions

Prefer the Polar Development CLI (`dev/cli/`, alias `dev`) — the same path local developers use.
See `dev/cli/README.md` for the full command list. Do **not** use `dev docker` (the heavier
image-based stack from the `local-environment` skill) unless you specifically need it.
Standard lint/test commands live in `server/AGENTS.md` and `clients/AGENTS.md`.

**Day-to-day start sequence**

```bash
# Once per VM boot (Docker isn't managed by systemd here):
sudo dockerd > /tmp/dockerd.log 2>&1 &

dev up --skip-integrations   # deps, infra (incl. Tinybird), migrations, builds
dev seed                     # sample orgs/products + admin@polar.sh (NOT part of `dev up`)
dev start                    # api + worker + web (+ stripe) in tmux session `polar`
# Stop with:  dev stop
# Status:     dev status
```

`--skip-integrations` avoids interactive GitHub/Stripe prompts. `dev up` does **not** load
sample data; run `dev seed` afterward. That creates
`admin@polar.sh` with access to seeded orgs (notably `admin-org` with a `Pro` product, plus
`acme-corp`, `polar`, etc.). Login OTP codes print in the API pane. If seed says "Already
seeded" (exit 2), the DB already has `acme-corp` — use `dev seed --reset` only when you
intentionally want a wipe.

`dev start` ends by *attaching* to the `polar` tmux session; in a non-interactive agent shell,
create/attach then immediately `tmux detach-client -s polar`, or run `dev api` / `dev worker` /
`dev web` as individual detached processes. The stripe pane of `dev start` will prompt to
install the Stripe CLI via Homebrew — decline on Linux (no Homebrew); checkout/payment testing
needs a real Stripe sandbox later (`dev stripe`, see the `local-environment` skill's
`payment-testing` rule).

**One-time shell wiring** (specific to the Cursor Cloud VM snapshot — verify before relying on
any of it, none of it holds in other cloud containers): `./dev/cli/install` adds the `dev`
alias; Node 24 is installed via nvm; `uv` is at `~/.local/bin/uv`. Source `~/.bashrc` (or start
a login shell) so `nvm use 24` and the `dev` alias are active. Where the alias is absent, call
`./dev/cli/dev` directly. The root `.nvmrc` pins the exact Node 24 version for the whole repo.

**Docker caveats** (again Cursor Cloud VM specific). `/etc/docker/daemon.json` is pinned to
`fuse-overlayfs` with `features.containerd-snapshotter: false` — required for Docker 29 in that
VM; don't remove it. The `ubuntu` user is in the `docker` group. Elsewhere the file may not
exist and the daemon may run as root on `overlayfs`; check `docker info` rather than assuming.

**Backend config artifacts.** Config import fails without the email renderer binary
(`server/emails/bin/react-email-pkg`, built by `dev up` / `uv run task emails`) → pydantic
`EMAIL_RENDERER_BINARY_PATH` error. `server/.env` is **not** among them for tests:
under `POLAR_ENV=testing` (which `tests/conftest.py` forces) `polar/config.py` loads the
committed `server/.env.testing`. Run `./dev/setup-environment` before starting
Docker Compose from the workspace root so it has its root `.env`.
`dev status` reports "Worker unknown (check manually)" by design —
confirm with `pgrep -af dramatiq` or the `polar` tmux pane.

**Tests need no manual DB setup** — an autouse `sqlalchemy_utils` fixture creates and drops
`polar_test_<worker_id>` (`polar_test_master` without xdist), not `polar_test` itself. From `server/`, run
`POLAR_ENV=testing uv run --locked python -m pytest -n auto --dist=loadgroup`.
Append a test path to run a subset.
`dev/create-test-db` creates a plain, unmigrated `polar_test` and is not part of this path.
