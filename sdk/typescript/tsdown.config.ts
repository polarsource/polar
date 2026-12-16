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
    "src/2026-04/index.ts",
    "src/2026-04/services/**/*.ts",
    "src/2026-10/index.ts",
    "src/2026-10/services/**/*.ts",
    "src/2027-01/index.ts",
    "src/2027-01/services/**/*.ts",
  ],
  format: ["esm", "cjs"],
  dts: true,
  sourcemap: true,
  clean: true,
});
