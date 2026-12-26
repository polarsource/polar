#!/usr/bin/env bash
set -euo pipefail

SPEC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SPECS_DIR="$(cd "${SPEC_DIR}/.." && pwd)"
SERVER_DIR="$(cd "${SPECS_DIR}/.." && pwd)"

trace_dir="$(mktemp -d /tmp/polar-traces.XXXXXX)"
rc=0
(
    cd "$SERVER_DIR"
    POLAR_ENV=testing POLAR_DUMP_TLA_TRACE_DIR="$trace_dir" \
        uv run --locked python -m pytest -p no:cov tests/reducer/test_state_machine.py
) || rc=$?
if [ "$rc" -eq 0 ]; then
    for mode in numeric unique last; do
        "${SPECS_DIR}/run.sh" --trace reducer_billing "${mode}.cfg" "${trace_dir}/${mode}.tla" || {
            rc=$?
            break
        }
    done
fi
rm -rf "$trace_dir"
exit "$rc"
