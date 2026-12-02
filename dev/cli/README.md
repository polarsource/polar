# The Polar Development CLI

A CLI tool to streamline Polar development environment setup and management.

## Installation

Run the install script to add the `dev` alias to your shell:

```bash
./dev/cli/install
source ~/.zshrc  # or restart your terminal
```

Now you can use `dev` from anywhere in the repo.

## Privacy & Analytics

The CLI collects anonymous usage analytics to help improve the tool. This includes:

- Command name and flags used (secrets/tokens are automatically redacted)
- Operating system
- Git user name and email (for identification)

To disable analytics, set either environment variable:

- `DEV_CLI_NO_ANALYTICS=1` — Polar-specific opt-out
- `DO_NOT_TRACK=1` — Standard privacy flag

## Commands

### Environment Setup

```bash
dev up                  # Full setup: install deps, start infra, run migrations
dev up --clean          # Clean setup (re-runs all steps)
dev down                # Stop all infrastructure
dev down --volumes      # Stop and remove all data
dev reset               # Reset everything to test dev up from scratch
dev reset --force       # Reset without confirmation
```

### Running Services

```bash
dev start               # Start all services (api, worker, web, stripe) in tmux
dev stop                # Stop all services (kills the tmux session)
dev api                 # Start backend API (port 8000)
dev api --port 8080     # Start on custom port
dev web                 # Start frontend (port 3000)
dev web --port 3001     # Start on custom port
dev worker              # Start background job worker
dev switch my-branch    # Stop web, checkout branch, wipe .next, relaunch web
dev switch -b my-branch # ...creating the branch (git checkout -b)
dev switch -i my-branch # ...and reinstall JS deps (skips package prebuilds)
dev otp                 # Print a login code for the sign-in waiting in the browser
dev otp me@example.com  # ...for a specific email
```

### Database

```bash
dev db migrate          # Run database migrations
dev db rollback <rev>   # Roll back a migration, even one from another branch
dev db reset            # Reset database to clean state
dev db reset --force    # Reset without confirmation
```

### Diagnostics

```bash
dev status              # Show environment status
dev logs --errors       # Latest API and worker errors, with tracebacks
dev logs api            # Recent API log records (also: worker, --since 10m, --request <id>)
dev doctor              # Check prerequisites and configuration
dev seed                # Load sample data
dev seed --reset        # Recreate database and load fresh seed data
dev help                # Show all commands
```

### End-to-end Tests

```bash
dev e2e setup                       # Organization token and settings for the Playwright E2E tests
dev e2e setup --org acme-corp       # Pick the organization up front instead of being asked
dev e2e run                         # Run the Playwright E2E tests against the local stack
dev e2e run trial --headed          # Only files matching "trial", with a visible browser
```

### Visual Regression Testing

```bash
dev snap                            # Interactive: pick branch and URLs to test
dev snap --branch my-feature        # Test a specific branch
dev snap --url /dashboard/settings  # Test specific URL(s)
dev snap --detect                   # Auto-detect URLs from git diff
dev snap --viewport desktop,mobile  # Test multiple viewports
dev snap --interactive              # Show browser (headed mode)
```

Captures before/after screenshots across branches and generates a visual diff report.

### Polar CLI from source

```bash
dev polar auth login --local        # Any `polar` command, run from clients/packages/cli/src
dev polar config validate               # Runs in your current directory, e.g. clients/apps/demo-app
dev polar --link                    # Make `dev polar` work in any directory
dev polar --unlink                  # Make `dev` work inside the Polar repo only
```

`--link` updates the `dev` alias in your shell config so that `dev polar` runs this
repo's CLI in projects outside it; every other `dev` command stops there.

`--unlink` puts the repo-only alias back. The path to this repo is saved in
`~/.config/polar/dev_cli_path`.

Arguments pass straight through. Like the released binary, it ignores `.env` files in the
current directory, so a `POLAR_ACCESS_TOKEN` in an app's `.env.local` doesn't override your
saved session.

### Share a local server

```bash
dev share                           # Share the running web app at your Tailscale address
dev share --docs                    # Share the running docs preview
dev share 8080                      # Share the server on any port
dev share --stop                    # Stop sharing
```

Without a port it shares the first web app (or docs preview) it finds running; pass the
port when several instances run.

Only people on the tailnet can open the link, and only while your machine is awake
and the server is running.

## Docker dev environment

One shared infra stack (postgres, redis, minio, tinybird) plus one app stack (api, worker, web) per worktree, each on its own DB / Redis index / buckets. Service-aware commands auto-route by service name (`api`/`worker`/`web` → this instance, `db`/`redis`/`minio`/`tinybird` → shared). `dev docker --help` for the full list.

```bash
dev docker up                           # shared infra (if needed) + this instance's app stack
dev docker logs api                     # follow logs (auto-routes to the right project)
dev docker exec db psql -U polar -l     # one-off command in any container
dev docker down                         # stop this instance (--all to also stop shared)
```

## Adding New Steps

The `dev up` command runs steps from `up_steps/` in alphabetical order. Each step file needs:

```python
from shared import Context, console, step_status

NAME = "Human readable name"

def run(ctx: Context) -> bool:
    """Execute the step. Return True on success."""
    # ctx.clean - if --clean flag was passed
    # ctx.skip_integrations - if --skip-integrations was passed
    # ctx.database_name - if --database-name was passed
    step_status(True, "Did something", "details")
    return True
```

Files are named with number prefixes to control order: `01_check_prerequisites.py`, `02_setup_node.py`, etc.

## Adding New Commands

Commands in `commands/` are auto-registered. Each command file needs:

```python
import typer
from shared import console

def register(app: typer.Typer, prompt_setup: callable) -> None:
    @app.command()
    def mycommand() -> None:
        """Command description."""
        console.print("Hello!")
```

The `prompt_setup` callback checks if the environment is ready and offers to run `dev up` if not.
