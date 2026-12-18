#!/bin/bash
# Prepares a Claude Code on the web container to run the test suites and linters.
# Mirrors .github/workflows/test_server.yaml rather than `dev up`, which is built for
# interactive local development. No `set -e`: steps are advisory and the summary reports
# failures, so one broken step never blocks the session.
#
# Three modes:
#   (no argument)  the SessionStart hook. Does the quick steps, starts the services in the
#                  background and returns, so sessions that need no services never wait.
#   --services     the background part: Docker, PostgreSQL, Redis, MinIO, Tinybird, the
#                  test template database and the frontend install.
#   --wait         blocks until the background part is done and prints its result. Run it
#                  before backend tests, frontend commands or starting the app.
set -uo pipefail
MODE="${1:-}"

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TMP="${TMPDIR:-/tmp}"
LOG="$TMP/polar-session-start.log"
CONTAINERD_PIDFILE=/run/docker/containerd/containerd.pid
DOCKERD_PIDFILE=/var/run/docker.pid
DOCKERD_LOG="$TMP/polar-dockerd.log"
COMPOSE=(docker compose --project-directory "$ROOT" --env-file "$ROOT/.env")
# uv needs ~/.local/bin first; /usr/local/bin is appended because its node symlink is
# older than the one already on PATH and the workspace does not support it.
export PATH="$HOME/.local/bin:$PATH:/usr/local/bin"
SELF="$ROOT/.claude/hooks/session-start.sh"
STATUS="$TMP/polar-services.status"
SUMMARY="$TMP/polar-services.summary"
SERVICES_PIDFILE="$TMP/polar-services.pid"
TEMPLATE_READY="$TMP/polar-template-db.ready"

if [ "$MODE" = "--wait" ]; then
  if [ ! -f "$STATUS" ]; then
    echo "The background setup was never started. Run: $SELF"
    exit 1
  fi
  for _ in $(seq 1 900); do
    [ "$(cat "$STATUS" 2>/dev/null)" = "starting" ] || break
    if ! kill -0 "$(cat "$SERVICES_PIDFILE" 2>/dev/null)" 2>/dev/null; then
      # It may have finished between the two checks.
      [ "$(cat "$STATUS" 2>/dev/null)" = "starting" ] && echo died >"$STATUS"
      break
    fi
    sleep 1
  done
  cat "$SUMMARY" 2>/dev/null
  case "$(cat "$STATUS" 2>/dev/null)" in
    ready) exit 0 ;;
    starting) echo "The background setup is still running after 15 minutes. See $LOG." ;;
    died) echo "The background setup stopped before it finished. See $LOG, then run: $SELF" ;;
  esac
  exit 1
fi

# A resumed session may still have the background part running; one is enough.
services_starting() {
  [ "$(cat "$STATUS" 2>/dev/null)" = "starting" ] &&
    kill -0 "$(cat "$SERVICES_PIDFILE" 2>/dev/null)" 2>/dev/null
}

# A running background part is still writing to the log. Otherwise keep the last run's
# log next to the new one, so a rerun does not lose what the first start did.
if [ "$MODE" != "--services" ] && ! services_starting; then
  if [ -s "$LOG" ]; then mv -f "$LOG" "$LOG.previous"; fi
  : > "$LOG"
fi

FAILURES=()
NOTES=()

# The environment's setup script installs Node; this catches it drifting from .nvmrc.
NODE_WANTED="v$(tr -d '[:space:]v' < "$ROOT/.nvmrc" 2>/dev/null)"
NODE_ACTIVE="$(node --version 2>/dev/null)"
if [ "$NODE_ACTIVE" != "$NODE_WANTED" ]; then
  NOTES+=("Node is ${NODE_ACTIVE:-missing} but .nvmrc pins $NODE_WANTED. Update NODE_VERSION in the cloud environment's setup script.")
fi

step() {
  local name="$1" start rc=0
  shift
  start=$(date +%s)
  printf '\n=== %s ===\n' "$name" >> "$LOG"
  "$@" >> "$LOG" 2>&1 || rc=1
  [ $rc -eq 0 ] || FAILURES+=("$name")
  printf '%s: %s (%ss)\n' "$name" \
    "$([ $rc -eq 0 ] && echo ok || echo FAILED)" \
    "$(( $(date +%s) - start ))" >> "$LOG"
  return $rc
}

# An "optional" step is a pure optimisation, kept out of FAILURES so the summary only
# reports what actually breaks a test run.
reap() {
  local name="$1" pid="$2" logfile="$3" optional="${4:-}" rc=0
  wait "$pid" || rc=1
  printf '\n=== %s (background) ===\n' "$name" >> "$LOG"
  cat "$logfile" >> "$LOG" 2>/dev/null
  if [ $rc -eq 0 ]; then
    printf '%s: ok\n' "$name" >> "$LOG"
  elif [ -n "$optional" ]; then
    printf '%s: skipped, continuing\n' "$name" >> "$LOG"
  else
    FAILURES+=("$name")
    printf '%s: FAILED\n' "$name" >> "$LOG"
  fi
}

PRIVILEGED=()
if [ "$(id -u)" -ne 0 ] && sudo -n true >/dev/null 2>&1; then
  PRIVILEGED=(sudo -n)
fi

# A resumed container keeps /run, and dockerd hangs trusting an orphaned pidfile.
# Test the pid rather than the process name: an unrelated containerd also matches.
clear_stale_docker_state() {
  local pidfile
  for pidfile in "$CONTAINERD_PIDFILE" "$DOCKERD_PIDFILE"; do
    if [ -f "$pidfile" ] &&
      ! "${PRIVILEGED[@]}" kill -0 "$(cat "$pidfile" 2>/dev/null)" 2>/dev/null; then
      "${PRIVILEGED[@]}" rm -f "$pidfile" /var/run/docker.sock
    fi
  done
}

start_dockerd() {
  clear_stale_docker_state
  setsid nohup "${PRIVILEGED[@]}" dockerd >>"$DOCKERD_LOG" 2>&1 &
}

# There is no systemd here, so `dev up`'s `systemctl start docker` cannot work.
# Readiness is checked later, so a daemon slow to boot is not written off.
launch_dockerd() {
  docker info >/dev/null 2>&1 && return 0
  command -v dockerd >/dev/null 2>&1 || return 1

  if [ "$(id -u)" -ne 0 ] && [ ${#PRIVILEGED[@]} -eq 0 ]; then
    echo "dockerd requires root and passwordless sudo is unavailable"
    return 1
  fi

  : >"$DOCKERD_LOG"
  start_dockerd
}

wait_dockerd() {
  for _ in $(seq 1 60); do
    docker info >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

# A daemon that never came up is restarted once: a manual restart has recovered it in
# seconds where the first boot hung past the timeout.
ensure_dockerd() {
  wait_dockerd && return 0

  if pgrep -x dockerd >/dev/null; then
    echo "dockerd running but not answering after 60s; restarting it once"
    "${PRIVILEGED[@]}" pkill -x dockerd
  else
    echo "dockerd exited before becoming ready; last lines of $DOCKERD_LOG:"
    tail -n 20 "$DOCKERD_LOG"
    echo "restarting it once"
  fi
  sleep 2
  printf '\n--- restart ---\n' >>"$DOCKERD_LOG"
  start_dockerd
  wait_dockerd && return 0

  echo "dockerd still not ready; last lines of $DOCKERD_LOG:"
  tail -n 20 "$DOCKERD_LOG"
  return 1
}

# pnpm 12 is a native binary that its postinstall swaps in for a shebang-less shim. The
# image's older pnpm switches to the packageManager version without running that
# postinstall, so on a turbo cache miss every task fails with "Exec format error".
ensure_pnpm() {
  local version prefix current
  version=$(sed -n 's/.*"packageManager": *"pnpm@\([0-9.]*\).*/\1/p' \
    "$ROOT/clients/package.json")
  if [ -z "$version" ]; then
    echo "no pnpm version in clients/package.json packageManager; using pnpm on PATH"
    return 0
  fi
  prefix="$HOME/.local/share/polar-pnpm/$version"

  # Asked from clients/: pnpm reports the version pinned by the nearest package.json, and
  # the repo root pins a different one.
  current=$(readlink -f "$(command -v pnpm)" 2>/dev/null)
  if [ -n "$current" ] && [ "$(head -c 4 "$current")" = $'\x7fELF' ] &&
    [ "$(cd "$ROOT/clients" && "$current" --version 2>/dev/null)" = "$version" ]; then
    return 0
  fi

  echo "installing native pnpm $version"
  [ -x "$prefix/bin/pnpm" ] ||
    npm install -g --prefix "$prefix" "pnpm@$version" || return 1
  mkdir -p "$HOME/.local/bin"
  ln -sf "$prefix/bin/pnpm" "$HOME/.local/bin/pnpm"
  ln -sf "$prefix/bin/pnpx" "$HOME/.local/bin/pnpx"
}

report() {
  if [ ${#FAILURES[@]} -gt 0 ]; then
    echo "Setup steps that FAILED: ${FAILURES[*]}"
    echo "Check $LOG before trusting a test run."
  fi
  for note in ${NOTES+"${NOTES[@]}"}; do echo "Note: $note"; done
}

# The docs tell agents to run `dev` and `just`. The environment's setup script installs
# just; this catches a container where it is missing. A symlink would break `dev`, which
# finds the CLI next to its own path.
link_dev_tools() {
  mkdir -p "$HOME/.local/bin"
  printf '#!/bin/bash\nexec "%s/dev/cli/dev" "$@"\n' "$ROOT" >"$HOME/.local/bin/dev"
  chmod +x "$HOME/.local/bin/dev"
  command -v just >/dev/null 2>&1 || uv tool install rust-just
}

# The other import-blocking artifact. polar.config only checks that the path exists, so
# fall back to the stub test_sdk.yaml already relies on rather than leaving it unimportable.
# pkg downloads a Node base binary and that download drops now and then; a retry gets it.
# -s, not -f: an empty stub left by an earlier failed run must be rebuilt.
build_email_renderer() {
  local attempt
  for attempt in 1 2 3; do
    uv run --directory "$ROOT/server" task emails && return 0
    echo "email renderer build failed (attempt $attempt of 3)"
    sleep 2
  done
  return 1
}

if [ "$MODE" != "--services" ]; then
  # Compose needs the workspace .env for PostgreSQL and MinIO.
  if [ ! -f "$ROOT/.env" ] || [ ! -f "$ROOT/server/.env" ] ||
    [ ! -f "$ROOT/clients/apps/web/.env.local" ]; then
    step "env files" "$ROOT/dev/setup-environment"
  fi

  step "dev tools" link_dev_tools

  # --dev carries pytest, mypy, ruff, fakeredis and xdist.
  step "uv sync" uv sync --dev --frozen --directory "$ROOT/server"

  if [ ! -s "$ROOT/server/emails/bin/react-email-pkg" ]; then
    if ! step "email renderer" build_email_renderer; then
      mkdir -p "$ROOT/server/emails/bin"
      touch "$ROOT/server/emails/bin/react-email-pkg"
      NOTES+=("Email renderer build failed; stubbed the binary so polar.config imports. Tests that actually render an email will fail -- run 'uv run task emails' in server/ to fix.")
    fi
  fi

  # The background part builds the template database. The line is a test, not a plain export,
  # so the variable only appears once the template exists.
  # At most once: the env file outlives a single run and would grow unboundedly.
  if [ -n "${CLAUDE_ENV_FILE:-}" ] &&
    ! grep -q POLAR_TEST_DATABASE_TEMPLATE "$CLAUDE_ENV_FILE" 2>/dev/null; then
    echo "if [ -f \"$TEMPLATE_READY\" ]; then export POLAR_TEST_DATABASE_TEMPLATE=\"polar_test\"; fi" \
      >> "$CLAUDE_ENV_FILE"
  fi

  if ! services_starting; then
    echo starting >"$STATUS"
    : >"$SUMMARY"
    setsid nohup "$SELF" --services >>"$LOG" 2>&1 </dev/null &
    echo $! >"$SERVICES_PIDFILE"
  fi

  echo "Polar environment: Python tools are ready. Log: $LOG"
  echo "Docker, PostgreSQL, Redis, MinIO, Tinybird, the test database and the frontend install" \
    "are starting in the background and take about a minute."
  echo "Before backend tests, frontend commands or starting the app, run: $SELF --wait"
  report
  echo "If a PDF or invoice test fails on missing CJK glyphs:" \
    "apt-get install -y --no-install-recommends fonts-noto-cjk"
  exit 0
fi

DOCKER_LAUNCHED=0
step "docker daemon" launch_dockerd && DOCKER_LAUNCHED=1

# The image pull and the frontend install share nothing with the Python setup, so they
# run underneath it. The pull waits for the daemon inside the job to keep that overlap.
PULL_LOG="$TMP/polar-compose-pull.log"
PULL_PID=
pull_images() {
  wait_dockerd || return 1
  "${COMPOSE[@]}" pull --quiet db redis minio minio-setup
}
if [ "$DOCKER_LAUNCHED" -eq 1 ]; then
  pull_images >"$PULL_LOG" 2>&1 &
  PULL_PID=$!
fi

PNPM_LOG="$TMP/polar-pnpm-install.log"
{ ensure_pnpm && pnpm --dir "$ROOT/clients" install --frozen-lockfile; } >"$PNPM_LOG" 2>&1 &
PNPM_PID=$!

# Pre-warming only, so a Docker Hub 429 must not read as a broken environment.
[ -n "$PULL_PID" ] && reap "image pull" "$PULL_PID" "$PULL_LOG" optional

# MinIO can refuse connections for a few seconds after its healthcheck passes.
# `run`, not `up -d`: this container exits when the bucket script finishes, so only
# `run` propagates that script's exit code.
setup_minio_buckets() {
  local attempt
  for attempt in 1 2 3 4 5; do
    "${COMPOSE[@]}" run --rm -T minio-setup && return 0
    echo "minio bucket setup failed (attempt $attempt of 5)"
    if [ "$attempt" -lt 5 ]; then sleep 3; fi
  done
  return 1
}

PG_OK=0
if [ "$DOCKER_LAUNCHED" -eq 1 ] && step "docker daemon ready" ensure_dockerd; then
  # --wait uses the healthchecks the compose file declares. Tinybird is started on its own
  # below: its image is large and must not hold up PostgreSQL.
  if step "infrastructure" "${COMPOSE[@]}" up -d --wait --wait-timeout 120 db redis minio; then
    PG_OK=1
    step "minio buckets" setup_minio_buckets
  else
    "${COMPOSE[@]}" ps -a >> "$LOG" 2>&1
    "${COMPOSE[@]}" logs --tail 20 >> "$LOG" 2>&1
  fi
else
  NOTES+=("Docker daemon unavailable, so PostgreSQL and MinIO are not running. Skipped the template database and the pytest warm-up; backend tests will fail until the daemon is up. See $LOG and $DOCKERD_LOG.")
fi

# With Tinybird up, its tests stop skipping and deploy the schema with `tb`, so the CLI
# comes first. Same locked install as test_server.yaml.
install_tinybird_cli() {
  local project="$ROOT/.github/tinybird-test-image"
  uv sync --frozen --no-install-project --project "$project" --python 3.11 || return 1
  mkdir -p "$HOME/.local/bin"
  ln -sf "$project/.venv/bin/tb" "$HOME/.local/bin/tb"
}

# The API and worker read the token from server/.env. Without it every Tinybird call
# fails. The container is healthy before /tokens answers, so the fetch is retried.
save_tinybird_token() {
  local address token=
  address=$("${COMPOSE[@]}" port tinybird 7181) || return 1
  for _ in $(seq 1 60); do
    token=$(curl -sf "http://$address/tokens" |
      python3 -c "import sys, json; print(json.load(sys.stdin)['admin_token'])" 2>/dev/null) &&
      [ -n "$token" ] && break
    token=
    sleep 2
  done
  if [ -z "$token" ]; then
    echo "Tinybird served no token after 120s; last container log lines:"
    "${COMPOSE[@]}" logs --tail 20 tinybird
    return 1
  fi
  grep -qF "POLAR_TINYBIRD_API_TOKEN=\"$token\"" "$ROOT/server/.env" 2>/dev/null && return 0

  TINYBIRD_TOKEN="$token" uv run --no-project --with python-dotenv python - "$ROOT/dev/cli" <<'PY' || return 1
import os
import sys

sys.path.insert(0, sys.argv[1])
import secrets_io

token = os.environ["TINYBIRD_TOKEN"]
secrets_io.ensure_secrets_file()
secrets_io.update_secrets(
    {
        "POLAR_TINYBIRD_API_TOKEN": token,
        "POLAR_TINYBIRD_READ_TOKEN": token,
        "POLAR_TINYBIRD_CLICKHOUSE_TOKEN": token,
    }
)
PY
  "$ROOT/dev/setup-environment"
}

setup_tinybird() {
  install_tinybird_cli || return 1
  "${COMPOSE[@]}" -f "$ROOT/docker-compose.yml" -f "$ROOT/.claude/hooks/tinybird-cloud.compose.yml" \
    up -d --wait --wait-timeout 300 tinybird || return 1
  save_tinybird_token
}

TINYBIRD_LOG="$TMP/polar-tinybird.log"
TINYBIRD_PID=
if [ "$PG_OK" -eq 1 ]; then
  setup_tinybird >"$TINYBIRD_LOG" 2>&1 &
  TINYBIRD_PID=$!
fi

# Lets each xdist worker clone a migrated database instead of replaying the whole alembic
# history. `task db_recreate` does this from config but replays every migration each run.
build_template_db() {
  "$ROOT/dev/create-test-db" || return 1
  POLAR_ENV=testing uv run --directory "$ROOT/server" task db_migrate
}
if [ "$PG_OK" -eq 1 ] && step "test template db" build_template_db; then
  # Exported in-process too, so the warm-up below clones rather than re-migrating.
  export POLAR_TEST_DATABASE_TEMPLATE="polar_test"
  touch "$TEMPLATE_READY"
  NOTES+=("POLAR_TEST_DATABASE_TEMPLATE=polar_test is set, so pytest clones a pre-migrated database per xdist worker. If you ADD a migration this session, re-run 'POLAR_ENV=testing uv run task db_migrate' in server/ to refresh the template, or the cloned schema will be stale.")
else
  # Kept across hook runs while the template is intact, so a resumed session keeps cloning.
  rm -f "$TEMPLATE_READY"
fi

# Warms the mypy cache. Detached and never waited for: it is the slowest step and only
# speeds up the first typecheck.
MYPY_LOG="$TMP/polar-mypy-warm.log"
setsid nohup uv run --directory "$ROOT/server" mypy --num-workers 4 polar scripts tests benchmarks \
  >"$MYPY_LOG" 2>&1 </dev/null &

# Warms bytecode and absorbs a first-run database flake. Needs Postgres even though these
# tests never query it, because an autouse session fixture creates a database regardless.
if [ "$PG_OK" -eq 1 ]; then
  step "warm pytest" env POLAR_ENV=testing uv run --directory "$ROOT/server" \
    python -m pytest tests/kit/test_address.py -q --no-cov -p no:randomly
fi

reap "pnpm install" "$PNPM_PID" "$PNPM_LOG"

# Optional: without Tinybird its tests skip themselves and everything else still runs.
if [ -n "$TINYBIRD_PID" ]; then
  reap "tinybird" "$TINYBIRD_PID" "$TINYBIRD_LOG" optional
  if ! grep -q '^POLAR_TINYBIRD_API_TOKEN="..*"' "$ROOT/server/.env" 2>/dev/null; then
    NOTES+=("Tinybird is not set up, so its tests skip and dashboard pages that query it are slow or fail. See the tinybird section of $LOG.")
  fi
fi

{
  if [ ${#FAILURES[@]} -eq 0 ]; then
    echo "Polar services are ready for tests and the app. Log: $LOG"
  else
    echo "Polar services did not all start. Log: $LOG"
  fi
  report
} >"$SUMMARY"
if [ ${#FAILURES[@]} -gt 0 ]; then echo failed >"$STATUS"; else echo ready >"$STATUS"; fi
