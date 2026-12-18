import { dirname, join } from 'node:path'
import { Effect, type FileSystem } from 'effect'
import {
  BillingConfigError,
  type ConfigDocument,
  type Format,
  type LoadedConfig,
  type SourceLocation,
} from '@/schemas/BillingConfig'

export interface Installer {
  readonly command: (
    fs: FileSystem.FileSystem,
    root: string,
  ) => Effect.Effect<ReadonlyArray<string>>
  readonly installed: (
    fs: FileSystem.FileSystem,
    root: string,
  ) => Effect.Effect<boolean>
}

export interface Manifest {
  readonly file: string
  readonly project: string
}

export interface Language {
  readonly title: string
  readonly format: Format
  readonly extension: string
  readonly extensions: ReadonlyArray<string>
  readonly defaultFiles: ReadonlyArray<string>
  readonly manifests: ReadonlyArray<Manifest>
  readonly installer: Installer | undefined
  readonly load: (
    fs: FileSystem.FileSystem,
    file: string,
  ) => Effect.Effect<LoadedConfig, BillingConfigError>
  readonly render: (
    document: ConfigDocument,
  ) => Effect.Effect<string, BillingConfigError>
  readonly locate: (
    config: LoadedConfig,
    path: SourcePath,
    got: unknown,
    target: 'key' | 'value',
  ) => SourceLocation | undefined
  readonly remove: (
    config: LoadedConfig,
    removals: ReadonlyArray<Removal>,
  ) => Removed
}

export type SourcePath = ReadonlyArray<string | number>

export interface Removal {
  readonly section: string
  readonly id: string
}

export interface Removed {
  readonly source: string
  readonly missing: ReadonlyArray<Removal>
}

export const escapePattern = (text: string) =>
  text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

export const span = (
  source: string,
  offset: number,
  length: number,
): SourceLocation => {
  const before = source.slice(0, offset)
  return {
    line: before.split('\n').length,
    column: offset - before.lastIndexOf('\n'),
    length,
  }
}

export const findIn = (
  source: string,
  pattern: RegExp,
  from: number,
  to: number,
) => {
  const match = pattern.exec(source.slice(from, to))
  return match === null
    ? undefined
    : { offset: from + match.index, length: match[0].length }
}

export const readSource = (fs: FileSystem.FileSystem, file: string) =>
  fs.readFileString(file).pipe(
    Effect.mapError(
      (error) =>
        new BillingConfigError({
          message: `Could not read ${file}`,
          cause: error,
        }),
    ),
  )

export const exists = (fs: FileSystem.FileSystem, path: string) =>
  fs.exists(path).pipe(Effect.orElseSucceed(() => false))

export const ancestors = (from: string) => {
  const directories = [from]
  for (let parent = dirname(from); parent !== directories.at(-1);) {
    directories.push(parent)
    parent = dirname(parent)
  }
  return directories
}

export const findUp = (
  fs: FileSystem.FileSystem,
  from: string,
  names: ReadonlyArray<string>,
) =>
  Effect.gen(function* () {
    for (const directory of ancestors(from)) {
      for (const name of names) {
        if (yield* exists(fs, join(directory, name))) return directory
      }
    }
    return undefined
  })

// Export lists unset fields as null; these two mean "one-time" and stay.
const ONE_TIME_NULLS = new Set([
  'recurring_interval',
  'recurring_interval_count',
])

const dropNulls = (item: unknown, keep: ReadonlySet<string>): unknown => {
  if (Array.isArray(item)) return item.map((entry) => dropNulls(entry, keep))
  if (typeof item !== 'object' || item === null) return item
  return Object.fromEntries(
    Object.entries(item)
      .filter(([key, value]) => value !== null || keep.has(key))
      .map(([key, value]) => [key, dropNulls(value, keep)]),
  )
}

export const dropOptionalNulls = (document: ConfigDocument) =>
  dropNulls(document, ONE_TIME_NULLS) as ConfigDocument

export const isEmpty = (document: ConfigDocument) =>
  Object.values(document).every(
    (section) => !Array.isArray(section) || section.length === 0,
  )

const pathOf = (location: string) =>
  [...location.matchAll(/\["?([^"\]]+)"?\]/g)].map(([, key]) => key).join('.')

const reason = (error: BillingConfigError | Error) => {
  const [problem = '', location = ''] = error.message.split('\n')
  const path = pathOf(location)
  if (path === '') return problem
  return problem === 'Expected no excess property'
    ? `Not supported yet: ${path}`
    : `${problem} at ${path}`
}

export const unwritable =
  (title: string) => (error: BillingConfigError | Error) =>
    new BillingConfigError({
      message: `This version of the CLI can't write your catalog as ${title}`,
      hint: reason(error),
    })

export const advised =
  (advice: string) =>
  ({ message, hint }: BillingConfigError) =>
    new BillingConfigError({
      message,
      hint: [advice, hint].filter(Boolean).join(' '),
    })
