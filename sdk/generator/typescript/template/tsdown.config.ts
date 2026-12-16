import { defineConfig } from "tsdown";

export default defineConfig({
  entry: [
    "src/index.ts",
    "src/auth/index.ts",
    "src/auth/aws.ts",
    "src/auth/github-actions.ts",
    "src/auth/polar-cli.ts",
    "src/auth/gcp.ts",
    "src/auth/vercel.ts",
    "src/metering/index.ts",
    "src/metering/queue/redis.ts",
    "src/outpost/index.ts",
{% for version in ir.versions %}
    "src/{{ version.version }}/index.ts",
    "src/{{ version.version }}/services/**/*.ts",
{% endfor %}
  ],
  format: ["esm", "cjs"],
  dts: true,
  sourcemap: true,
  clean: true,
});
