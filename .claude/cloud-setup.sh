#!/usr/bin/env bash
# Setup script of the `polar` Claude Code cloud environment. This file is the source of
# truth: after changing it, paste it into the environment's setup script (claude.ai, Admin
# settings, Cloud environments, polar, Edit). See dev/CLOUD_AGENTS.md.
#
# Runs as root before Claude Code starts. Its files are snapshotted and reused by later
# sessions, so it installs what is slow and changes rarely. Per-session work (starting
# Docker and the services) stays in .claude/hooks/session-start.sh, which also repairs
# anything here that drifts from the repo. It must finish in about five minutes or its
# result is not cached.
set -euo pipefail

# Keep in sync with .python-version, .nvmrc and "packageManager" in clients/package.json.
UV_VERSION=0.11.24
PYTHON_VERSION=3.14.6
NODE_VERSION=24.23.0
PNPM_VERSION=12.25.1
# The services the session-start hook starts. Keep in sync with docker/compose.infra.yml.
IMAGES=(
  postgres:18.6-bookworm
  redis:alpine@sha256:7c001f908c1ff6b7cb87fabf75dce17abea4de0f4a4a1e26d94a43a7c2a4ddb2
  bitnamilegacy/minio:2024.5.28
  bitnamilegacy/minio-client:2024.5.24
  tinybirdco/tinybird-local:latest
)

# Replaces the image's uv in place. Without one, uv goes to ~/.local/bin.
UV_BIN_DIR="$HOME/.local/bin"
if command -v uv >/dev/null 2>&1; then
  UV_BIN_DIR="$(dirname "$(command -v uv)")"
fi
mkdir -p "$UV_BIN_DIR"
export PATH="$UV_BIN_DIR:$PATH"
curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" |
  env UV_UNMANAGED_INSTALL="$UV_BIN_DIR" sh
uv python install "$PYTHON_VERSION"
uv python find "$PYTHON_VERSION"

# The image puts Node 22 first on PATH; ~/.local/bin comes before it.
# Explicit && chains: set -e does not apply inside a function called behind ||.
install_node() {
  local dir="$HOME/.local/share/polar-node/v$NODE_VERSION" arch tarball tmp rc bin
  case "$(uname -m)" in x86_64) arch=x64 ;; aarch64) arch=arm64 ;; *) return 1 ;; esac
  tarball="node-v$NODE_VERSION-linux-$arch.tar.xz"
  if [ ! -x "$dir/bin/node" ]; then
    tmp=$(mktemp -d)
    curl -fsSL -o "$tmp/$tarball" "https://nodejs.org/dist/v$NODE_VERSION/$tarball" &&
      curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/SHASUMS256.txt" |
      grep " $tarball\$" | (cd "$tmp" && sha256sum -c -) &&
      mkdir -p "$dir" &&
      tar -xJf "$tmp/$tarball" -C "$dir" --strip-components=1
    rc=$?
    rm -rf "$tmp"
    [ $rc -eq 0 ] || { rm -rf "$dir"; return 1; }
  fi
  mkdir -p "$HOME/.local/bin"
  for bin in node npm npx corepack; do ln -sf "$dir/bin/$bin" "$HOME/.local/bin/$bin"; done
  "$HOME/.local/bin/node" --version
}
install_node || echo "Node install failed; the session-start hook will report the version mismatch"
export PATH="$HOME/.local/bin:$PATH"

# The image's pnpm switches to the packageManager version without running its
# postinstall, leaving a shim turbo can't exec. npm runs the postinstall.
# Optional: the session-start hook installs it too when it is missing.
install_pnpm() {
  local prefix="$HOME/.local/share/polar-pnpm/$PNPM_VERSION"
  npm install -g --prefix "$prefix" "pnpm@$PNPM_VERSION" || return 1
  mkdir -p "$HOME/.local/bin"
  ln -sf "$prefix/bin/pnpm" "$HOME/.local/bin/pnpm"
  ln -sf "$prefix/bin/pnpx" "$HOME/.local/bin/pnpx"
  "$HOME/.local/bin/pnpm" --version
}
install_pnpm || echo "pnpm install failed; the session-start hook will install it instead"

# AGENTS.md documents `just test`, `just lint-fix` and `just typecheck`.
uv tool install rust-just || echo "just install failed; the session-start hook will install it instead"

# Anonymous Docker Hub pulls from shared cloud IPs hit 429s; Google's public mirror of
# Docker Hub does not, and dockerd falls back to Hub for anything the mirror lacks.
# The file is snapshotted, so the session-start hook's dockerd uses the mirror too.
if [ ! -f /etc/docker/daemon.json ]; then
  mkdir -p /etc/docker
  echo '{"registry-mirrors": ["https://mirror.gcr.io"]}' >/etc/docker/daemon.json
fi

# Docker Hub can still answer 429, so back off rather than give up on the first one.
pull_with_retry() {
  local delay
  for delay in 15 30 60 0; do
    docker pull -q "$1" && return 0
    [ "$delay" -eq 0 ] || sleep "$delay"
  done
  return 1
}

# Images survive in the snapshot; the daemon does not, so stop it cleanly afterwards.
# A daemon that was already running is used and left running.
# Optional: a registry hiccup must not fail the session.
pull_images() {
  local started=0 dockerd_pid
  if ! docker info >/dev/null 2>&1; then
    setsid nohup dockerd >/tmp/setup-dockerd.log 2>&1 &
    started=1
    for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 1; done
  fi
  local pids=() image
  for image in "${IMAGES[@]}"; do pull_with_retry "$image" & pids+=($!); done
  local rc=0
  for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
  if [ "$started" -eq 1 ]; then
    dockerd_pid=$(cat /var/run/docker.pid 2>/dev/null)
    if [ -n "$dockerd_pid" ]; then
      kill "$dockerd_pid"
      for _ in $(seq 1 15); do kill -0 "$dockerd_pid" 2>/dev/null || break; sleep 1; done
    fi
  fi
  return $rc
}

# The script usually runs from the folder above the repositories.
find_repo() {
  local dir
  for dir in "$PWD" "$PWD"/*/; do
    dir="${dir%/}"
    [ -f "$dir/server/uv.lock" ] && [ -f "$dir/clients/pnpm-lock.yaml" ] && echo "$dir" && return 0
  done
  return 1
}

# Fills the uv cache, the pnpm store and pkg's Node base binary (~/.pkg-cache), which are
# snapshotted. The session-start hook then installs from them without downloading.
# pkg's download drops now and then, so the email build is retried.
# Optional: every step is repeated by the hook.
warm_repo_caches() {
  local repo attempt rc=0
  repo=$(find_repo) || { echo "no polar checkout found under $PWD"; return 1; }
  uv sync --dev --frozen --directory "$repo/server" || rc=1
  uv sync --frozen --no-install-project --project "$repo/.github/tinybird-test-image" \
    --python 3.11 || rc=1
  for attempt in 1 2 3; do
    uv run --directory "$repo/server" task emails && break
    [ "$attempt" -lt 3 ] || rc=1
  done
  # Turbo hashes clients/apps/web/.env.local into every build. Without it here, the builds
  # cached by this install never match the ones in a session, where the hook creates it.
  "$repo/dev/setup-environment" || rc=1
  pnpm --dir "$repo/clients" install --frozen-lockfile || rc=1
  return $rc
}

warm_repo_caches >/tmp/setup-warm-caches.log 2>&1 &
WARM_PID=$!
pull_images || echo "image pre-pull failed; the session-start hook will pull instead"
wait "$WARM_PID" || echo "cache warm-up failed; the session-start hook will install instead (see /tmp/setup-warm-caches.log)"
