#!/usr/bin/env bash
# Runs the three demos: Lean proofs + oracle, Hypothesis tests, TLA+ model checking.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

echo "== 1. Lean: check proofs and build the oracle"
(cd "$here/lean" && lake build)

echo "== 2. Hypothesis: properties and differential tests against Lean"
renderer="${POLAR_EMAIL_RENDERER_BINARY_PATH:-$(mktemp)}"
(cd "$here/../../server" && POLAR_EMAIL_RENDERER_BINARY_PATH="$renderer" \
  uv run --with hypothesis pytest "$here/hypothesis" -p no:cacheprovider \
  -o addopts="" --rootdir="$here/hypothesis" -rxX -q)

echo "== 3. TLA+: model-check subscription renewal"
jar="$here/tla/tla2tools.jar"
[ -f "$jar" ] || curl -sSfL -o "$jar" \
  https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar
for config in real real_large no_due_check no_for_update; do
  echo "-- $config"
  (cd "$here/tla" && java -cp "$jar" tlc2.TLC -noGenerateSpecTE -config "$config.cfg" -workers auto \
    -metadir "$here/tla/states/$config" SubscriptionCycle.tla \
    | grep -E "No error|Invariant .* is violated|distinct states") || true
done
