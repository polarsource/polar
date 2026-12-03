import path from "node:path";
import { defineConfig, type Rolldown } from "tsdown";

const RESOURCES = path.resolve("src/resources");

// Every version and both module formats must share one `Register` declaration
// for `declare module "@polar-sh/sdk/resources"` to reach all of them, so
// imports of src/resources stay external and resolve to the package's own subpath.
const shareResources: Rolldown.Plugin = {
  name: "polar-sdk-resources",
  resolveId: {
    order: "pre",
    handler(source, importer) {
      if (importer === undefined || !source.startsWith(".")) return null;
      const resolved = path
        .resolve(path.dirname(importer), source)
        .replace(/(\.d)?\.[mc]?[jt]s$/, "");
      if (resolved !== RESOURCES) return null;
      return { id: "@polar-sh/sdk/resources", external: true };
    },
  },
};

export default defineConfig({
  entry: [
    "src/index.ts",
    "src/metering/index.ts",
    "src/metering/queue/redis.ts",
    "src/outpost/index.ts",
    "src/resources.ts",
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
  // User plugins skip the CommonJS declaration build, input options don't.
  inputOptions: (options) => ({
    ...options,
    plugins: [shareResources, options.plugins],
  }),
});
