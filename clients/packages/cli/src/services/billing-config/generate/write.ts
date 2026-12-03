import { basename, dirname, extname, join, resolve } from 'node:path'
import { Effect, type FileSystem } from 'effect'
import { BillingConfigError, type LoadedConfig } from '@/schemas/BillingConfig'
import {
  GENERATED_LANGUAGES,
  type GeneratedLanguage,
  GENERATORS,
} from '@/services/billing-config/generate'
import {
  generate,
  type Generator,
  isGenerated,
  link,
  type LinkGenerator,
  specifierOf,
} from '@/services/billing-config/generate/contract'
import { namesOf, unreadable } from '@/services/billing-config/generate/names'
import { typescript } from '@/services/billing-config/generate/typescript'
import { findConfigFile } from '@/services/billing-config/load'
import { ancestors, exists } from '@/services/billing-config/languages/language'

export interface GenerateOptions {
  readonly language: GeneratedLanguage | undefined
  readonly out: string | undefined
  readonly check: boolean
  readonly directory: string
}

export type Status = 'written' | 'unchanged' | 'outdated' | 'missing'

export interface Generated {
  readonly config: string
  readonly file: string
  readonly language: GeneratedLanguage
  readonly status: Status
}

/** How many names a file holds. A file that imports the config's types has none. */
export interface Counted extends Generated {
  readonly events: number
  readonly meters: number
  readonly benefits: number
  readonly products: number
}

type Load = (file: string) => Effect.Effect<LoadedConfig, BillingConfigError>

const languageOfFile = (path: string) =>
  GENERATED_LANGUAGES.find(
    (language) => extname(GENERATORS[language].file) === extname(path),
  )

const isTypeScript = (config: string) => /\.[cm]?ts$/.test(config)

const languageOfConfig = (config: string) =>
  isTypeScript(config) ? ('ts' as const) : undefined

const detect = (
  fs: FileSystem.FileSystem,
  directories: ReadonlyArray<string>,
) =>
  Effect.gen(function* () {
    const manifests = directories.flatMap((directory) =>
      GENERATED_LANGUAGES.flatMap((language) =>
        GENERATORS[language].manifests.map((manifest) => ({
          language,
          path: join(directory, manifest),
        })),
      ),
    )
    for (const { language, path } of manifests) {
      if (yield* exists(fs, path)) return language
    }
    return yield* new BillingConfigError({
      message: 'Could not tell which language to generate',
      hint: `Pass --language with one of: ${GENERATED_LANGUAGES.join(', ')}.`,
    })
  })

const save = (
  fs: FileSystem.FileSystem,
  target: string,
  source: string,
  generator: Generator,
  check: boolean,
) =>
  Effect.gen(function* () {
    const current = yield* fs
      .readFileString(target)
      .pipe(Effect.orElseSucceed(() => undefined))
    if (current?.replaceAll('\r\n', '\n') === source) {
      return 'unchanged' as const
    }
    if (current !== undefined && !isGenerated(current, generator)) {
      return yield* new BillingConfigError({
        message: `${target} exists and was not written by polar config generate`,
        hint: 'Pass --out with another path, or remove the file first.',
      })
    }
    if (check) return current === undefined ? 'missing' : 'outdated'
    yield* fs.makeDirectory(dirname(resolve(target)), { recursive: true }).pipe(
      Effect.andThen(fs.writeFileString(target, source)),
      Effect.mapError(
        (error) =>
          new BillingConfigError({
            message: `Could not write ${target}`,
            hint: error.message,
          }),
      ),
    )
    return 'written' as const
  })

const linked = (
  fs: FileSystem.FileSystem,
  generator: LinkGenerator,
  config: string,
  file: string,
  check: boolean,
) =>
  Effect.gen(function* () {
    const specifier = specifierOf(generator, config, file)
    if (specifier === undefined) {
      return yield* new BillingConfigError({
        message: `${generator.file} can only type the SDK from a TypeScript or JavaScript config, not ${basename(config)}`,
        hint: `Move the config to polar.config.ts, or pass --language with one of: ${GENERATED_LANGUAGES.filter((language) => language !== 'ts').join(', ')}.`,
      })
    }
    const source = link(generator, basename(config), specifier)
    return yield* save(fs, file, source, generator, check)
  })

/**
 * Writes the declaration that types the SDK from a TypeScript config next to
 * it. Returns the file, or undefined for any other config.
 */
export const declareTypes = (fs: FileSystem.FileSystem, config: string) =>
  Effect.gen(function* () {
    if (!isTypeScript(config)) return undefined
    const file = join(dirname(config), typescript.file)
    yield* linked(fs, typescript, config, file, false)
    return file
  })

export const write =
  (fs: FileSystem.FileSystem, load: Load) =>
  (
    given: string | undefined,
    { language, out, check, directory }: GenerateOptions,
  ) =>
    Effect.gen(function* () {
      const config = yield* findConfigFile(fs, given)
      const chosen =
        language ??
        (out === undefined ? undefined : languageOfFile(out)) ??
        languageOfConfig(config) ??
        (yield* detect(fs, [
          ...ancestors(resolve(dirname(config))),
          ...ancestors(resolve(directory)),
        ]))
      const generator: Generator = GENERATORS[chosen]
      const extension = extname(generator.file)
      if (out !== undefined && extname(out) !== extension) {
        return yield* new BillingConfigError({
          message: `${out} is not a ${generator.title} file`,
          hint: `Give --out a path that ends in ${extension}.`,
        })
      }
      const file = out ?? join(dirname(config), generator.file)
      if (generator.kind === 'link') {
        return {
          config,
          file,
          language: chosen,
          status: yield* linked(fs, generator, config, file, check),
        } satisfies Generated
      }
      const loaded = yield* load(config)
      const reason = unreadable(loaded.input)
      if (reason !== undefined) {
        return yield* new BillingConfigError({
          message: `Could not read the names in ${loaded.file}`,
          hint: `${reason} Run polar config validate to see what to fix.`,
        })
      }
      const source = generate(loaded.input, generator, basename(loaded.file))
      const names = namesOf(loaded.input)
      return {
        config: loaded.file,
        file,
        language: chosen,
        status: yield* save(fs, file, source, generator, check),
        events: names.events.length,
        meters: names.meters.length,
        benefits: names.benefits.length,
        products: names.products.length,
      } satisfies Counted
    })
