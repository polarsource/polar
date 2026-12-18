import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import { mkdir, mkdtemp, realpath, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { BunServices } from '@effect/platform-bun'
import { Effect, FileSystem } from 'effect'
import type { BillingConfigError } from '@/schemas/BillingConfig'
import { loader } from '@/services/billing-config/load'
import { loadFailure } from '@/services/billing-config/languages/typescript'

const source = [
  '{',
  '  "meters": [',
  '    {',
  '      "external_id": "tool-calls",',
  '      "filter": { "conjunction": "qwe", "clauses": [] }',
  '    }',
  '  ]',
  '}',
].join('\n')

const load = (file?: string) =>
  Effect.runPromise(
    Effect.gen(function* () {
      return yield* loader(yield* FileSystem.FileSystem)(file)
    }).pipe(Effect.provide(BunServices.layer)),
  )

let directory: string

beforeEach(async () => {
  directory = await mkdtemp(join(tmpdir(), 'polar-sdk-'))
})

afterEach(async () => {
  await rm(directory, { recursive: true, force: true })
})

const write = async (content: string, name = 'polar.json') => {
  const file = join(directory, name)
  await mkdir(dirname(file), { recursive: true })
  await writeFile(file, content)
  return file
}

const explain = (file: string, error: unknown) =>
  Effect.runPromise(
    Effect.gen(function* () {
      return yield* loadFailure(yield* FileSystem.FileSystem, file, error)
    }).pipe(Effect.provide(BunServices.layer)),
  )

const failure = (promise: Promise<unknown>) =>
  promise.then(
    () => {
      throw new Error('expected failure')
    },
    (error: unknown) => error as BillingConfigError,
  )

describe('load', () => {
  test('keeps the source text next to the parsed JSON', async () => {
    const config = await load(await write(source))
    expect(config.source).toBe(source)
    expect(config.input).toEqual(JSON.parse(source))
    expect(config.generated).toBe(false)
  })

  test('evaluates the default export of a TypeScript file and keeps its source', async () => {
    const file = await write(
      [
        "const meter = { external_id: 'tool-calls' as const }",
        'export default { meters: [meter] }',
      ].join('\n'),
      'polar.config.ts',
    )
    const config = await load(file)
    expect(config.generated).toBe(true)
    expect(config.input).toEqual({ meters: [{ external_id: 'tool-calls' }] })
    expect(config.source).toContain("external_id: 'tool-calls' as const")
  })

  test('calls a default exported function, sync or async', async () => {
    const sync = await load(
      await write("export default () => ({ meters: ['sync'] })", 'sync.ts'),
    )
    const async = await load(
      await write(
        "export default async () => ({ meters: ['async'] })",
        'async.ts',
      ),
    )
    expect(sync.input).toEqual({ meters: ['sync'] })
    expect(async.input).toEqual({ meters: ['async'] })
  })

  test('reports a default exported function that throws', async () => {
    const error = await failure(
      load(
        await write(
          'export default () => { throw new Error("boom") }',
          'throws.ts',
        ),
      ),
    )
    expect(error.message).toContain('Could not load')
    expect(error.hint).toContain('boom')
  })

  test('points at an unknown key and suggests the closest one', async () => {
    const thrown = (extra: string) =>
      [
        "const price = { meter: 'extra_hd_image' }",
        `throw Object.assign(new Error('Product "pro" references unknown meter "' + price.meter + '".'), ${extra})`,
      ].join('\n')
    const current = await failure(
      load(
        await write(
          thrown("{ reference: price.meter, known: ['extra_hd_images'] }"),
          'current.ts',
        ),
      ),
    )
    expect(current.message).toMatch(/Could not load .*current\.ts:1:24$/)
    expect(current.hint).toBe(
      'Product "pro" references unknown meter "extra_hd_image". Did you mean "extra_hd_images"?',
    )
    const older = await failure(load(await write(thrown('{}'), 'older.ts')))
    expect(older.message).toMatch(/Could not load .*older\.ts:1:24$/)
    expect(older.hint).toBe(
      'Product "pro" references unknown meter "extra_hd_image".',
    )
  })

  test('requires a default exported object from a script', async () => {
    const error = await failure(
      load(await write('export const config = {}', 'polar.config.ts')),
    )
    expect(error.message).toContain('does not default export')
  })

  test('reports scripts that fail to load', async () => {
    const error = await failure(
      load(await write('throw new Error("boom")', 'polar.config.js')),
    )
    expect(error.message).toContain('Could not load')
    expect(error.hint).toContain('boom')
  })

  test('rejects unsupported file types', async () => {
    const error = await failure(load(await write('meters: []', 'polar.yaml')))
    expect(error.message).toContain('is not a supported config file')
    expect(error.hint).toBe('Use a .ts, .json or .js file.')
  })

  test('reports invalid JSON', async () => {
    const error = await failure(load(await write('{ "meters": [')))
    expect(error._tag).toBe('BillingConfigError')
    expect(error.message).toContain('is not valid JSON')
  })

  test.each([
    [
      'a missing comma',
      '{\n  "meters": [\n    { "external_id": "a" }\n    { "external_id": "b" }\n  ]\n}',
      ':4:5 A comma is missing before this.',
    ],
    [
      'a trailing comma',
      '{\n  "meters": [],\n}',
      ':3:1 A property name in double quotes is missing here, or the comma before it should go.',
    ],
    [
      'a comment',
      '{\n  // mine\n  "meters": []\n}',
      ':2:3 JSON does not allow comments.',
    ],
  ])('says where %s is in invalid JSON', async (_, source, expected) => {
    const file = await write(source)

    const error = await failure(load(file))

    expect(error.hint).toBe(`${file}${expected}`)
  })

  test('says so when a JSON config is empty', async () => {
    const error = await failure(load(await write('')))

    expect(error.hint).toBe('The file is empty.')
  })

  test('says when the file does not exist', async () => {
    const error = await failure(load(join(directory, 'missing.ts')))
    expect(error.message).toBe(
      `${join(directory, 'missing.ts')} does not exist`,
    )
    expect(error.hint).toBeUndefined()
  })

  test('points at the line of a syntax error', async () => {
    const bunBuildMessage = Object.assign(new Error('Unexpected end of file'), {
      position: { line: 2, column: 12, lineText: '  meters: (' },
    })
    const error = await explain('broken.ts', bunBuildMessage)
    expect(error.message).toBe('Could not parse broken.ts:2:12')
    expect(error.hint).toBe('Unexpected end of file')
  })

  test('tells you to install a package the script imports', async () => {
    const error = await failure(
      load(
        await write(
          "import { defineConfig } from '@polar-sh/nope'\nexport default defineConfig({})",
          'polar.config.ts',
        ),
      ),
    )
    expect(error.message).toContain('Could not load')
    expect(error.hint).toBe(
      'It imports @polar-sh/nope, which is not installed. Run npm install @polar-sh/nope.',
    )
  })

  const importing = async (specifier: string) =>
    failure(
      load(
        await write(
          `import config from '${specifier}'\nexport default config`,
          'polar.config.ts',
        ),
      ),
    )

  const installPackage = (name: string, entry: string) =>
    Promise.all([
      write(
        JSON.stringify({
          name,
          type: 'module',
          exports: { '.': './index.js' },
        }),
        `node_modules/${name}/package.json`,
      ),
      write(entry, `node_modules/${name}/index.js`),
    ])

  test('names the package manager of the project in the install hint', async () => {
    await write('', 'pnpm-lock.yaml')
    const error = await importing('lodash/fp')
    expect(error.hint).toBe(
      'It imports lodash/fp, which is not installed. Run pnpm add lodash.',
    )
  })

  test('does not tell you to install a specifier that is not a package name', async () => {
    const error = await importing('@/plans')
    expect(error.hint).toBe('It imports @/plans, which could not be resolved.')
  })

  test('does not tell you to install a specifier under the tsconfig baseUrl', async () => {
    await write(
      '{\n  // the project root\n  "compilerOptions": { "baseUrl": "." },\n}',
      'tsconfig.json',
    )
    await write('', 'lib/other.ts')
    const error = await importing('lib/extra')
    expect(error.hint).toBe(
      'It imports lib/extra, which could not be resolved.',
    )
  })

  test('does not tell you to install a specifier matching a tsconfig path', async () => {
    await write(
      '{ "compilerOptions": { "paths": { "plans/*": ["./missing/*"] } } }',
      'tsconfig.json',
    )
    const error = await importing('plans/free')
    expect(error.hint).toBe(
      'It imports plans/free, which could not be resolved.',
    )
  })

  test('says when an installed package does not export the subpath', async () => {
    await installPackage('pkg', 'export default {}')
    const file = await realpath(await write('', 'polar.config.ts'))
    const bunResolveMessage = Object.assign(
      new Error(`Cannot find package 'pkg' imported from ${file}`),
      { specifier: 'pkg/nope', referrer: file },
    )
    const error = await explain(file, bunResolveMessage)
    expect(error.hint).toBe('It imports pkg/nope, which pkg does not export.')
  })

  test('names the dependency that imports a package that is missing', async () => {
    await installPackage(
      'outer',
      "import inner from 'inner'\nexport default inner",
    )
    const error = await importing('outer')
    expect(error.hint).toBe(
      `${join('node_modules', 'outer', 'index.js')} imports inner, which could not be resolved.`,
    )
  })

  test("says Yarn Plug'n'Play is not supported", async () => {
    await write('', '.pnp.cjs')
    const error = await importing('@polar-sh/nope')
    expect(error.hint).toBe(
      "It imports @polar-sh/nope, which could not be resolved. Yarn Plug'n'Play is not supported.",
    )
  })
})

describe('load without a file', () => {
  const cwd = process.cwd()

  beforeEach(() => process.chdir(directory))
  afterEach(() => process.chdir(cwd))

  test('picks the first default file name that exists', async () => {
    await write(source)
    await write("export default { meters: ['ts'] }", 'polar.config.ts')
    const config = await load()
    expect(config.file).toBe('polar.config.ts')
    expect(config.input).toEqual({ meters: ['ts'] })
  })

  test('falls back to polar.json', async () => {
    await write(source)
    expect((await load()).file).toBe('polar.json')
  })

  test('fails when no default file exists', async () => {
    const error = await failure(load())
    expect(error.message).toContain('No billing config file found')
    expect(error.hint).toContain('polar.config.ts')
  })
})
