#!/bin/bash
# Startup script for Polar API and Worker services in development mode
# This script handles dependency installation, email template building,
# database migrations, and service startup with hot-reloading.

set -euo pipefail

cd /app/server

echo "=== Polar Backend Startup ==="
echo "Service: ${1:-api}"

# Retry a command a few times with linear backoff. Container startup pulls git
# dependencies over the network (e.g. the dramatiq fork), and Docker's embedded
# DNS can flap transiently — a single failure shouldn't kill the whole boot.
retry() {
    local -r max="${RETRY_MAX:-3}"
    local n=1
    until "$@"; do
        if (( n >= max )); then
            echo "ERROR: '$*' failed after ${max} attempts" >&2
            return 1
        fi
        echo "'$*' failed (attempt ${n}/${max}); retrying in $(( n * 5 ))s..." >&2
        sleep $(( n * 5 ))
        n=$(( n + 1 ))
    done
}

# Reconcile the virtualenv against the lockfile on every boot. This is a fast
# no-op when already in sync, and — unlike an mtime check — it also repairs a
# venv whose interpreter no longer matches .python-version (e.g. after a base
# image bump), which would otherwise fail lazily in a later `uv run`.
echo "Syncing Python dependencies..."
retry uv sync --frozen

# Build email templates for this architecture (API only to avoid race conditions)
# The binary must be built for the container's architecture (Linux), not host (macOS)
ARCH=$(uname -m)
EMAIL_MARKER="emails/bin/.built-${ARCH}"
if [[ "${1:-api}" == "api" ]] && [[ ! -f "$EMAIL_MARKER" ]]; then
    echo "Building email templates for ${ARCH}..."
    cd emails
    export CI=true
    # Clean previous builds (may be from different architecture)
    rm -rf dist
    rm -f bin/react-email-pkg bin/.built-* 2>/dev/null || true
    # Point pnpm at the mounted store volume for faster installs via env var,
    # so we don't mutate the bind-mounted (and git-tracked) pnpm-workspace.yaml.
    export pnpm_config_store_dir=/root/.local/share/pnpm/store
    # Install dependencies (uses shared pnpm store for speed)
    pnpm install --frozen-lockfile
    # Build: tsdown compiles TypeScript, pkg creates standalone binary
    pnpm exec tsdown
    pnpm exec pkg package.json
    # Mark as built for this architecture
    touch "bin/.built-${ARCH}"
    cd ..
    echo "Email templates built for ${ARCH}"
elif [[ "${1:-api}" == "worker" ]] && [[ ! -f "$EMAIL_MARKER" ]]; then
    echo "Waiting for API to build email templates..."
    while [[ ! -f "$EMAIL_MARKER" ]]; do
        sleep 2
    done
    echo "Email templates ready"
else
    echo "Email templates already built for ${ARCH}"
fi

# Generate JWKS if not present
if [[ ! -f ".jwks.json" ]]; then
    echo "Generating development JWKS..."
    uv run python -c "
from authlib.jose import JsonWebKey, KeySet
options = {'kid': 'polar_dev', 'use': 'sig'}
key = JsonWebKey.generate_key('RSA', 2048, options, is_private=True)
keyset = KeySet(keys=[key])
with open('.jwks.json', 'w') as f:
    f.write(keyset.as_json(is_private=True))
"
    echo "JWKS generated"
else
    echo "JWKS already exists"
fi

# Wait for database to be ready
echo "Waiting for database..."
max_attempts=30
attempt=0
while ! pg_isready -h "$POLAR_POSTGRES_HOST" -p "$POLAR_POSTGRES_PORT" -U "$POLAR_POSTGRES_USER" -q; do
    attempt=$((attempt + 1))
    if [[ $attempt -ge $max_attempts ]]; then
        echo "ERROR: Database not ready after $max_attempts attempts"
        exit 1
    fi
    echo "Database not ready, waiting... (attempt $attempt/$max_attempts)"
    sleep 2
done
echo "Database is ready"

if [[ "${1:-api}" == "api" ]]; then
    READ_USER="${POLAR_POSTGRES_READ_USER:-polar_read}"
    echo "Bootstrapping per-instance DB '$POLAR_POSTGRES_DATABASE'..."
    PGPASSWORD="$POLAR_POSTGRES_PWD" createdb -h "$POLAR_POSTGRES_HOST" \
        -p "$POLAR_POSTGRES_PORT" -U "$POLAR_POSTGRES_USER" \
        -O "$POLAR_POSTGRES_USER" "$POLAR_POSTGRES_DATABASE" 2>/dev/null || true
    PGPASSWORD="$POLAR_POSTGRES_PWD" psql -h "$POLAR_POSTGRES_HOST" \
        -p "$POLAR_POSTGRES_PORT" -U "$POLAR_POSTGRES_USER" \
        -d "$POLAR_POSTGRES_DATABASE" -v ON_ERROR_STOP=1 -v read_user="$READ_USER" <<SQL >/dev/null
GRANT CONNECT ON DATABASE "$POLAR_POSTGRES_DATABASE" TO :"read_user";
GRANT USAGE ON SCHEMA public TO :"read_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"read_user";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO :"read_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO :"read_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO :"read_user";
SQL
    echo "Running database migrations..."
    uv run alembic upgrade head
    echo "Migrations complete"
else
    echo "Skipping migrations (handled by API service)"
    # Wait a bit for API to run migrations first
    sleep 10
fi

# Auto-discover Tinybird token
# Always refresh the token from the running Tinybird container, since it
# generates a new admin token on each startup and any token from server/.env
# may be stale.
if [[ -n "${POLAR_TINYBIRD_CLICKHOUSE_URL:-}" ]]; then
    TINYBIRD_HOST=$(echo "$POLAR_TINYBIRD_CLICKHOUSE_URL" | sed 's|http://||' | cut -d: -f1)
    TINYBIRD_API="http://${TINYBIRD_HOST}:7181"
    echo "Fetching Tinybird admin token from ${TINYBIRD_API}..."
    max_attempts=30
    attempt=0
    while true; do
        TB_TOKEN=$(curl -sf "${TINYBIRD_API}/tokens" 2>/dev/null \
            | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['admin_token'])" 2>/dev/null) && break
        attempt=$((attempt + 1))
        if [[ $attempt -ge $max_attempts ]]; then
            echo "WARNING: Could not fetch Tinybird token after $max_attempts attempts, continuing without it"
            break
        fi
        sleep 2
    done
    if [[ -n "${TB_TOKEN:-}" ]]; then
        export POLAR_TINYBIRD_API_TOKEN="$TB_TOKEN"
        export POLAR_TINYBIRD_CLICKHOUSE_TOKEN="$TB_TOKEN"
        export POLAR_TINYBIRD_READ_TOKEN="$TB_TOKEN"
        echo "Tinybird token configured"
    fi
fi

# Load seed data if database is empty (first run) - only for API
if [[ "${1:-api}" == "api" ]]; then
    # Check if any organizations exist to determine if seeds are needed
    echo "Checking for seed data..."
    SEED_CHECK=$(uv run python -c "
import asyncio
from polar.postgres import create_async_engine
from sqlalchemy import text

async def check():
    engine = create_async_engine()
    async with engine.connect() as conn:
        result = await conn.execute(text('SELECT COUNT(*) FROM organizations'))
        count = result.scalar()
        return count

count = asyncio.run(check())
print(count)
" 2>/dev/null || echo "0")

    if [[ "$SEED_CHECK" == "0" ]]; then
        echo "Loading seed data (first run)..."
        uv run task seeds_load || echo "Warning: Seed loading failed, continuing anyway"
        echo "Seed data loaded"
    else
        echo "Database already has data, skipping seed loading"
    fi
fi

# Start the requested service
case "${1:-api}" in
    api)
        echo "Starting API server with hot-reload..."
        echo "API will be available at http://localhost:8000"
        exec uv run uvicorn polar.app:app \
            --reload \
            --reload-dir polar \
            --host 0.0.0.0 \
            --port 8000 \
            --workers 1
        ;;
    worker)
        echo "Starting background worker with hot-reload..."
        exec uv run dramatiq \
            -p 1 \
            -t 1 \
            --queues high_priority medium_priority low_priority \
            --watch polar \
            -f polar.worker.scheduler:start \
            polar.worker.run
        ;;
    shell)
        echo "Starting shell..."
        exec /bin/bash
        ;;
    *)
        echo "Unknown service: $1"
        echo "Available services: api, worker, shell"
        exit 1
        ;;
esac
