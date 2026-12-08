import { dirname, join, relative, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { generateConfig } from '@polar-sh/config'
import { Effect, type FileSystem } from 'effect'
import { parse } from 'jsonc-parser'
import { BillingConfigError, CONFIG_FILES } from '@/schemas/BillingConfig'
import {
  ancestors,
  dropOptionalNulls,
  escapePattern,
  exists,
  findIn,
  findUp,
  type Installer,
  type Language,
  readSource,
  span,
  unwritable,
} from '@/services/billing-config/languages/language'
import { locateInScript } from '@/services/billing-config/languages/typescript/locate'
import { removeFromScript } from '@/services/billing-config/languages/typescript/remove'
import { closest } from '@/utils/closest'

const PACKAGE = '@polar-sh/config'
const MANIFEST = 'package.json'

const MANAGERS = ['pnpm', 'yarn', 'bun', 'npm'] as const
type PackageManager = (typeof MANAGERS)[number]

const LOCKFILES: ReadonlyArray<readonly [string, PackageManager]> = [
  ['pnpm-lock.yaml', 'pnpm'],
  ['yarn.lock', 'yarn'],
  ['bun.lock', 'bun'],
  ['bun.lockb', 'bun'],
  ['package-lock.json', 'npm'],
]

const DEPENDENCY_FIELDS = [
  'dependencies',
  'devDependencies',
  'peerDependencies',
  'optionalDependencies',
] as const

const TSCONFIG = 'tsconfig.json'
const PLUG_N_PLAY = '.pnp.cjs'

const MISSING_PACKAGE = /Cannot find package '([^']+)'/
const UNKNOWN_REFERENCE = /references unknown [\w ]+ "([^"]+)"\.$/
const PACKAGE_SPECIFIER =
  /^((?:@[a-z0-9][\w.-]*\/)?[a-z0-9][\w.-]*)(?:\/(.+))?$/i

interface Position {
  readonly line: number
  readonly column: number
}

const positionOf = (error: unknown): Position | undefined => {
  const position =
    typeof error === 'object' && error !== null && 'position' in error
      ? (error.position as Partial<Position> | null)
      : undefined
  return typeof position?.line === 'number' &&
    typeof position.column === 'number'
    ? { line: position.line, column: position.column }
    : undefined
}

const stringProperty = (error: unknown, key: string) => {
  const value =
    typeof error === 'object' && error !== null
      ? (error as Record<string, unknown>)[key]
      : undefined
  return typeof value === 'string' ? value : undefined
}

const isPathAlias = (
  fs: FileSystem.FileSystem,
  from: string,
  specifier: string,
) =>
  Effect.gen(function* () {
    const root = yield* findUp(fs, from, [TSCONFIG])
    if (root === undefined) return false
    const source = yield* fs
      .readFileString(join(root, TSCONFIG))
      .pipe(Effect.orElseSucceed(() => ''))
    const { baseUrl, paths } =
      (
        parse(source) as
          | { compilerOptions?: { baseUrl?: unknown; paths?: unknown } }
          | undefined
      )?.compilerOptions ?? {}
    const mapped = Object.keys(paths ?? {}).some((pattern) =>
      pattern.endsWith('*')
        ? specifier.startsWith(pattern.slice(0, -1))
        : specifier === pattern,
    )
    if (mapped || typeof baseUrl !== 'string') return mapped
    const head = specifier.split('/')[0]!
    const entries = yield* fs
      .readDirectory(join(root, baseUrl))
      .pipe(Effect.orElseSucceed((): Array<string> => []))
    return entries.some(
      (entry) => entry === head || entry.startsWith(`${head}.`),
    )
  })

const unresolvedHint = (
  fs: FileSystem.FileSystem,
  file: string,
  error: unknown,
  missing: string,
) =>
  Effect.gen(function* () {
    const config = yield* fs
      .realPath(resolve(file))
      .pipe(Effect.orElseSucceed(() => resolve(file)))
    const specifier = stringProperty(error, 'specifier') ?? missing
    const referrer = stringProperty(error, 'referrer') ?? config
    const importer =
      referrer === config ? 'It' : relative(dirname(config), referrer)
    const imports = `${importer} imports ${specifier}, which`
    const unresolved = `${imports} could not be resolved.`
    const from = dirname(referrer)
    const [, name, subpath] = PACKAGE_SPECIFIER.exec(specifier) ?? []
    if (
      name === undefined ||
      referrer.split(sep).includes('node_modules') ||
      (yield* isPathAlias(fs, from, specifier))
    ) {
      return unresolved
    }
    if ((yield* findUp(fs, from, [PLUG_N_PLAY])) !== undefined) {
      return `${unresolved} Yarn Plug'n'Play is not supported.`
    }
    const installed = yield* findUp(fs, from, [
      join('node_modules', name, MANIFEST),
    ])
    if (installed !== undefined) {
      return subpath === undefined
        ? unresolved
        : `${imports} ${name} does not export.`
    }
    const install = yield* installCommand(fs, from, name)
    return `${imports} is not installed. Run ${install.join(' ')}.`
  })

const knownOf = (error: unknown) => {
  const known =
    typeof error === 'object' && error !== null && 'known' in error
      ? error.known
      : undefined
  return Array.isArray(known)
    ? known.filter((key): key is string => typeof key === 'string')
    : []
}

const referenceFailure = (
  file: string,
  source: string,
  error: unknown,
  message: string,
) => {
  const wanted =
    stringProperty(error, 'reference') ?? UNKNOWN_REFERENCE.exec(message)?.[1]
  if (wanted === undefined) return undefined
  const literal = findIn(
    source,
    new RegExp(`(['"\`])${escapePattern(wanted)}\\1`),
    0,
    source.length,
  )
  const place =
    literal === undefined
      ? undefined
      : span(source, literal.offset, literal.length)
  const suggestion = closest(wanted, knownOf(error))
  return new BillingConfigError({
    message:
      place === undefined
        ? `Could not load ${file}`
        : `Could not load ${file}:${place.line}:${place.column}`,
    hint:
      suggestion === undefined
        ? message
        : `${message} Did you mean "${suggestion}"?`,
  })
}

export const loadFailure = (
  fs: FileSystem.FileSystem,
  file: string,
  error: unknown,
  source = '',
) =>
  Effect.gen(function* () {
    const message = error instanceof Error ? error.message : String(error)
    const missing = MISSING_PACKAGE.exec(message)?.[1]
    if (missing !== undefined) {
      return new BillingConfigError({
        message: `Could not load ${file}`,
        hint: yield* unresolvedHint(fs, file, error, missing),
      })
    }
    const position = positionOf(error)
    if (position !== undefined) {
      return new BillingConfigError({
        message: `Could not parse ${file}:${position.line}:${position.column}`,
        hint: message,
      })
    }
    return (
      referenceFailure(file, source, error, message) ??
      new BillingConfigError({
        message: `Could not load ${file}`,
        hint: message,
      })
    )
  })

const isManager = (value: string): value is PackageManager =>
  (MANAGERS as ReadonlyArray<string>).includes(value)

const declaredManager = (fs: FileSystem.FileSystem, root: string) =>
  fs.readFileString(join(root, MANIFEST)).pipe(
    Effect.map((source) => {
      const manifest = JSON.parse(source) as { packageManager?: unknown }
      const declared =
        typeof manifest.packageManager === 'string'
          ? manifest.packageManager.split('@')[0]!
          : ''
      return isManager(declared) ? declared : undefined
    }),
    Effect.orElseSucceed(() => undefined),
  )

const detectPackageManager = (fs: FileSystem.FileSystem, root: string) =>
  Effect.gen(function* () {
    for (const directory of ancestors(root)) {
      for (const [lockfile, manager] of LOCKFILES) {
        if (yield* exists(fs, join(directory, lockfile))) return manager
      }
      const declared = yield* declaredManager(fs, directory)
      if (declared !== undefined) return declared
    }
    return 'npm'
  })

const installCommand = (
  fs: FileSystem.FileSystem,
  root: string,
  name: string,
) =>
  Effect.map(detectPackageManager(fs, root), (manager) =>
    manager === 'npm' ? ['npm', 'install', name] : [manager, 'add', name],
  )

const installer: Installer = {
  command: (fs, root) => installCommand(fs, root, PACKAGE),
  installed: (fs, root) =>
    fs.readFileString(join(root, MANIFEST)).pipe(
      Effect.map((source) => {
        const manifest = JSON.parse(source) as Partial<
          Record<(typeof DEPENDENCY_FIELDS)[number], Record<string, unknown>>
        >
        return DEPENDENCY_FIELDS.some(
          (field) => PACKAGE in (manifest[field] ?? {}),
        )
      }),
      Effect.orElseSucceed(() => false),
    ),
}

export const typescript: Language = {
  title: 'TypeScript',
  format: 'ts',
  extension: '.ts',
  extensions: ['.ts', '.mts', '.cts', '.js', '.mjs', '.cjs'],
  defaultFiles: CONFIG_FILES.ts,
  manifests: [{ file: MANIFEST, project: 'TypeScript' }],
  installer,
  load: (fs, file) =>
    Effect.gen(function* () {
      const source = yield* readSource(fs, file)
      const exported = yield* Effect.tryPromise({
        try: async () => {
          const module = (await import(pathToFileURL(resolve(file)).href)) as {
            default?: unknown
          }
          return typeof module.default === 'function'
            ? ((await module.default()) as unknown)
            : module.default
        },
        catch: (error) => error,
      }).pipe(
        Effect.catch((error) =>
          Effect.flip(loadFailure(fs, file, error, source)),
        ),
      )
      const json = JSON.stringify(exported) as string | undefined
      if (json === undefined || !json.startsWith('{')) {
        return yield* new BillingConfigError({
          message: `${file} does not default export a billing config`,
          hint: 'Export the config object or a function returning it with `export default`.',
        })
      }
      return {
        file,
        source,
        input: JSON.parse(json) as unknown,
        generated: true,
      }
    }),
  render: (document) =>
    generateConfig(dropOptionalNulls(document)).pipe(
      Effect.mapError(unwritable('TypeScript')),
    ),
  locate: ({ source, input }, path, got) =>
    locateInScript(source, input, path, got),
  remove: ({ source }, removals) => removeFromScript(source, removals),
}
