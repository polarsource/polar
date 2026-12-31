#!/usr/bin/env bash
set -euo pipefail

SPECS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TLA2TOOLS_VERSION="v1.8.0"
TLA2TOOLS_URL="https://github.com/tlaplus/tlaplus/releases/download/${TLA2TOOLS_VERSION}/tla2tools.jar"
TLA2TOOLS_SHA256="b6cd3c359d6b9f5ee8af6699fb8e0e87606cbbff644954fbe79fd8f4b68da6f7"
TLA2TOOLS_JAR="${TLA2TOOLS_JAR:-/tmp/tla2tools-${TLA2TOOLS_VERSION}.jar}"
TEMURIN_IMAGE="eclipse-temurin:21-jre-alpine@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70"

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

ensure_tla2tools() {
    if [ ! -f "$TLA2TOOLS_JAR" ]; then
        echo "Downloading tla2tools.jar (${TLA2TOOLS_VERSION})..."
        local tmp_jar="${TLA2TOOLS_JAR}.tmp.$$"
        curl -fSL -o "$tmp_jar" "$TLA2TOOLS_URL"
        mv "$tmp_jar" "$TLA2TOOLS_JAR"
    fi

    local actual_sha
    actual_sha="$(sha256_file "$TLA2TOOLS_JAR")"
    if [ "$actual_sha" != "$TLA2TOOLS_SHA256" ]; then
        echo "Checksum mismatch for $TLA2TOOLS_JAR" >&2
        echo "  expected: $TLA2TOOLS_SHA256" >&2
        echo "  actual:   $actual_sha" >&2
        exit 1
    fi
}

has_compatible_java() {
    command -v java >/dev/null 2>&1 && java -cp "$TLA2TOOLS_JAR" tlc2.TLC -h >/dev/null 2>&1
}

run_tlc() {
    local spec_dir="$1"
    local tla_file="$2"
    local cfg_file="$3"

    echo "==> TLC: ${tla_file} (${cfg_file})"
    if has_compatible_java; then
        local metadir
        metadir="$(mktemp -d /tmp/tlc-states.XXXXXX)"
        local rc=0
        java -XX:+UseParallelGC -cp "$TLA2TOOLS_JAR" tlc2.TLC \
            -workers auto -deadlock -cleanup -noGenerateSpecTE \
            -metadir "$metadir" \
            -config "${spec_dir}/${cfg_file}" \
            "${spec_dir}/${tla_file}" || rc=$?
        rm -rf "$metadir"
        return "$rc"
    elif command -v docker >/dev/null 2>&1; then
        docker run --rm \
            -v "${spec_dir}:/specs:ro" \
            -v "${TLA2TOOLS_JAR}:/tla2tools.jar:ro" \
            -w /tmp \
            "$TEMURIN_IMAGE" \
            java -XX:+UseParallelGC -cp /tla2tools.jar tlc2.TLC \
            -workers auto -deadlock -cleanup -noGenerateSpecTE \
            -metadir /tmp/tlc-states \
            -config "/specs/${cfg_file}" \
            "/specs/${tla_file}"
    else
        echo "Error: neither a working Java runtime nor Docker is available." >&2
        exit 1
    fi
}

run_tlc_trace() {
    local spec_dir="$1"
    local cfg_file="$2"
    local trace_file="$3"
    local trace_dir="${spec_dir}/trace"
    local tla_matches=("${trace_dir}"/*.tla)

    if [ "${#tla_matches[@]}" -ne 1 ] || [ ! -f "${tla_matches[0]}" ]; then
        echo "Error: expected a single .tla trace validator in ${trace_dir}" >&2
        exit 1
    fi
    if [ ! -f "${trace_dir}/${cfg_file}" ]; then
        echo "Error: trace config not found: ${trace_dir}/${cfg_file}" >&2
        exit 1
    fi
    if [ ! -f "$trace_file" ]; then
        echo "Error: trace file not found: ${trace_file}" >&2
        exit 1
    fi
    trace_file="$(cd "$(dirname "$trace_file")" && pwd)/$(basename "$trace_file")"

    local tla_file
    tla_file="$(basename "${tla_matches[0]}")"

    echo "==> TLC trace validation: ${tla_file} (${cfg_file})"
    if has_compatible_java; then
        local metadir
        local staged_trace_dir
        metadir="$(mktemp -d /tmp/tlc-states.XXXXXX)"
        staged_trace_dir="$(mktemp -d /tmp/tlc-trace.XXXXXX)"
        local rc=0
        if cp "$trace_file" "${staged_trace_dir}/TraceData.tla"; then
            java -XX:+UseParallelGC \
                -DTLA-Library="${spec_dir}:${staged_trace_dir}" \
                -cp "$TLA2TOOLS_JAR" tlc2.TLC \
                -workers auto -cleanup -noGenerateSpecTE \
                -metadir "$metadir" \
                -config "${trace_dir}/${cfg_file}" \
                "${trace_dir}/${tla_file}" || rc=$?
        else
            rc=$?
        fi
        rm -rf "$metadir" "$staged_trace_dir"
        return "$rc"
    elif command -v docker >/dev/null 2>&1; then
        docker run --rm \
            -v "${spec_dir}:/specs:ro" \
            -v "${trace_file}:/trace/TraceData.tla:ro" \
            -v "${TLA2TOOLS_JAR}:/tla2tools.jar:ro" \
            -w /tmp \
            "$TEMURIN_IMAGE" \
            java -XX:+UseParallelGC \
            -DTLA-Library=/specs:/trace \
            -cp /tla2tools.jar tlc2.TLC \
            -workers auto -cleanup -noGenerateSpecTE \
            -metadir /tmp/tlc-states \
            -config "/specs/trace/${cfg_file}" \
            "/specs/trace/${tla_file}"
    else
        echo "Error: neither a working Java runtime nor Docker is available." >&2
        exit 1
    fi
}

run_expect_fail() {
    local cfg_rel="${1#specs/}"
    local spec_name="${cfg_rel%%/*}"
    local spec_dir="${SPECS_DIR}/${spec_name}"
    local cfg_in_dir="${cfg_rel#"${spec_name}"/}"
    local tla_matches=("${spec_dir}"/*.tla)

    if [ "${#tla_matches[@]}" -ne 1 ] || [ ! -f "${tla_matches[0]}" ]; then
        echo "Error: expected a single .tla module in ${spec_dir}" >&2
        exit 1
    fi

    local status=0
    run_tlc "$spec_dir" "$(basename "${tla_matches[0]}")" "$cfg_in_dir" || status=$?
    if [ "$status" -eq 12 ] || [ "$status" -eq 13 ]; then
        echo "==> Expected violation confirmed (TLC exit ${status}): ${cfg_rel}"
        return 0
    elif [ "$status" -eq 0 ]; then
        echo "Error: expected ${cfg_rel} to violate a property (exit 12/13), but TLC passed!" >&2
        exit 1
    else
        echo "Error: ${cfg_rel} failed with unexpected TLC exit code ${status} (expected 12 or 13)." >&2
        exit "$status"
    fi
}

run_all_traces() {
    local found=0
    local missing=0
    for spec_dir in "${SPECS_DIR}"/*/; do
        [ -d "$spec_dir" ] || continue
        local tla_matches=("${spec_dir}"*.tla)
        if [ "${#tla_matches[@]}" -ne 1 ] || [ ! -f "${tla_matches[0]}" ]; then
            continue
        fi
        found=1
        local spec_name
        spec_name="$(basename "${spec_dir%/}")"
        local trace_runner="${spec_dir}trace/run.sh"
        if [ ! -x "$trace_runner" ]; then
            echo "Error: spec '${spec_name}' is missing executable trace runner ${trace_runner} (required by ADR-0017)." >&2
            missing=1
            continue
        fi
        "$trace_runner"
    done

    if [ "$found" -eq 0 ]; then
        echo "No TLA+ specs found under ${SPECS_DIR}" >&2
        return 1
    fi
    if [ "$missing" -ne 0 ]; then
        return 1
    fi
}

ensure_tla2tools

if [ "${1:-}" = "--trace" ]; then
    if [ "$#" -eq 1 ]; then
        run_all_traces
        exit 0
    fi
    if [ "$#" -ne 4 ]; then
        echo "Usage: $0 --trace [<spec_name> <cfg_file> <trace_file>]" >&2
        exit 1
    fi
    run_tlc_trace "${SPECS_DIR}/${2}" "$3" "$4"
    exit 0
fi

if [ "${1:-}" = "--expect-fail" ]; then
    if [ "$#" -lt 2 ]; then
        echo "Usage: $0 --expect-fail <spec_cfg>..." >&2
        exit 1
    fi
    shift
    for arg in "$@"; do
        run_expect_fail "$arg"
    done
    exit 0
fi

if [ "$#" -gt 0 ]; then
    for arg in "$@"; do
        cfg_rel="${arg#specs/}"
        spec_name="${cfg_rel%%/*}"
        spec_dir="${SPECS_DIR}/${spec_name}"
        cfg_in_dir="${cfg_rel#"${spec_name}"/}"
        tla_matches=("${spec_dir}"/*.tla)
        if [ "${#tla_matches[@]}" -ne 1 ] || [ ! -f "${tla_matches[0]}" ]; then
            echo "Error: expected a single .tla module in ${spec_dir}" >&2
            exit 1
        fi
        run_tlc "$spec_dir" "$(basename "${tla_matches[0]}")" "$cfg_in_dir"
    done
    exit 0
fi

found=0
for spec_dir in "${SPECS_DIR}"/*/; do
    [ -d "$spec_dir" ] || continue
    tla_matches=("${spec_dir}"*.tla)
    if [ "${#tla_matches[@]}" -ne 1 ] || [ ! -f "${tla_matches[0]}" ]; then
        continue
    fi
    tla_file="$(basename "${tla_matches[0]}")"
    for cfg_path in "${spec_dir}"*.cfg; do
        [ -f "$cfg_path" ] || continue
        found=1
        run_tlc "${spec_dir%/}" "$tla_file" "$(basename "$cfg_path")"
    done
done

if [ "$found" -eq 0 ]; then
    echo "No TLA+ baseline specs found under ${SPECS_DIR}" >&2
    exit 1
fi
