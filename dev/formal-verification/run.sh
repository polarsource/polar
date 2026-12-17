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

echo "== 3. TLA+: renewal, usage billing and catalog migration"
jar="$here/tla/tla2tools.jar"
[ -f "$jar" ] || curl -sSfL -o "$jar" \
  https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar
run_tlc() {
  local spec="$1" config="$2"
  echo "-- $spec / $config"
  (cd "$here/tla" && java -cp "$jar" tlc2.TLC -noGenerateSpecTE -config "$config.cfg" \
    -workers auto -metadir "$here/tla/states/$config" "$spec.tla" \
    | grep -E "No error|Invariant .* is violated|distinct states") || true
}
for config in real real_large no_due_check no_for_update; do run_tlc SubscriptionCycle "$config"; done
for config in usage_same_subscription usage_shared_meter_background usage_shared_meter_sync \
  usage_no_rowcount_check usage_owned_windows_sync usage_owned_windows_no_check; do
  run_tlc UsageBilling "$config"
done
for config in migration_real migration_no_for_update migration_leaves_no_one; do
  run_tlc CatalogMigration "$config"
done
