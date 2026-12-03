import type { LinkGenerator } from '@/services/billing-config/generate/contract'

const SDK = '@polar-sh/sdk/resources'

/**
 * Imports name the config with the extension its output will have. Both
 * `bundler` and `nodenext` resolution map it back to the TypeScript source,
 * while an extensionless import fails under `nodenext` in an ESM package.
 */
const CONFIGS = {
  '.ts': '.js',
  '.mts': '.mjs',
  '.cts': '.cjs',
  '.js': '.js',
  '.mjs': '.mjs',
  '.cjs': '.cjs',
}

export const typescript: LinkGenerator = {
  kind: 'link',
  title: 'TypeScript',
  file: 'polar-env.d.ts',
  manifests: ['tsconfig.json', 'package.json'],
  comment: '//',
  directives: [],
  configs: CONFIGS,
  render: (specifier) =>
    [
      `import type { ResourcesOf } from "${SDK}";`,
      '',
      `declare module "${SDK}" {`,
      '  interface Register {',
      `    resources: ResourcesOf<typeof import(${specifier}).default>;`,
      '  }',
      '}',
    ].join('\n'),
}
