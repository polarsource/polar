#!/usr/bin/env bash
set -euo pipefail

binary=$PWD/$1
project=$(mktemp -d "$PWD/smoke.XXXXXX")
trap 'rm -rf "$project"' EXIT

mkdir "$project/src"
printf '{ "compilerOptions": { "paths": { "@/*": ["./src/*"] } } }\n' > "$project/tsconfig.json"
printf 'export const meters = {}\n' > "$project/src/meters.ts"
printf "import { defineConfig } from '@polar-sh/config'\nimport { meters } from '@/meters'\nexport default defineConfig({ meters: () => meters })\n" > "$project/polar.config.ts"

cd "$project"
"$binary" config generate polar.config.ts --language py --json
