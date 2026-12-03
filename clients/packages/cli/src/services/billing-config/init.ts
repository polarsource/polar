import { dirname, join, relative, resolve } from 'node:path'
import { Effect, type FileSystem, Schema } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  type AppliedEntry,
  BillingConfigError,
  type ConfigDocument,
  ConfigExport,
  type ExternalIdAssignment,
  type Format,
  ValidationErrors,
} from '@/schemas/BillingConfig'
import { apiUrl, withOrganization } from '@/services/api'
import {
  type Clients,
  importCatalogHint,
  pinnedApiVersion,
  transportErrors,
  unexpected,
} from '@/services/billing-config/api'
import { apply } from '@/services/billing-config/apply'
import { declareTypes } from '@/services/billing-config/generate/write'
import { loader } from '@/services/billing-config/load'
import { configCommand } from '@/utils/billing-config/command'
import { type Unkeyed, unkeyed } from '@/utils/billing-config/keys'
import { plural } from '@/utils/billing-config/problems'
import {
  exists,
  type Language,
  languageFor,
  LANGUAGES,
  advised,
  projectRootFor,
  projectsAt,
  writableLanguageOf,
} from '@/services/billing-config/languages'

export interface InitTarget {
  readonly directory: string
  readonly file: string | undefined
  readonly format: Format | undefined
  readonly org: string | undefined
}

interface PreparedFile {
  readonly file: string
  readonly format: Format
  readonly skipped: ConfigExport['skipped']
  readonly install: ReadonlyArray<string> | undefined
  readonly installDirectory: string | undefined
  readonly already_enabled: boolean
  readonly types?: string
}

export type Prepared =
  | (PreparedFile & {
      readonly status: 'written'
      readonly imported: Record<'meters' | 'benefits' | 'products', number>
      readonly keyed: ReadonlyArray<ExternalIdAssignment>
    })
  | (PreparedFile & {
      readonly status: 'kept'
      readonly drafted: ReadonlyArray<AppliedEntry>
    })

const EXPORT_SCOPES = [
  'organizations:read',
  'meters:read',
  'benefits:read',
  'products:read',
]

const UnsupportedResources = Schema.Struct({
  error: Schema.Literals([
    'ConfigUnsupportedResources',
    'ConfigTooManyResources',
  ]),
  detail: Schema.String,
})

const unsupportedResources = (
  response: HttpClientResponse.HttpClientResponse,
  organization: ActiveOrganization,
) =>
  HttpClientResponse.schemaBodyJson(UnsupportedResources)(response).pipe(
    Effect.map(
      ({ detail }) =>
        new BillingConfigError({
          message: `Config cannot manage everything in ${organization.name} yet`,
          hint: detail,
        }),
    ),
    Effect.option,
  )

const withoutDefaultSettings = (exported: ConfigExport): ConfigExport => {
  const { settings, ...rest } = exported.config
  const defaults = exported.default_settings
  if (settings === undefined || defaults === undefined) return exported

  const changed: Record<string, Record<string, unknown>> = {}
  for (const [group, fields] of Object.entries(settings)) {
    const fieldsChanged = Object.entries(
      fields as Record<string, unknown>,
    ).filter(([name, value]) => value !== defaults[group]?.[name])
    if (fieldsChanged.length > 0) {
      changed[group] = Object.fromEntries(fieldsChanged)
    }
  }

  return { ...exported, config: { settings: changed, ...rest } }
}

export const exportConfig = (
  clients: Clients,
  organization: ActiveOrganization,
  catalogId?: string,
) =>
  Effect.gen(function* () {
    const response = yield* clients[organization.environment].execute(
      HttpClientRequest.get(
        yield* apiUrl(organization.environment, '/config/'),
      ).pipe(
        withOrganization(organization.id),
        HttpClientRequest.setUrlParams(
          catalogId === undefined ? [] : [['catalog_id', catalogId]],
        ),
      ),
    )
    if (response.status === 409) {
      const unsupported = yield* unsupportedResources(response, organization)
      if (unsupported._tag === 'Some') return yield* unsupported.value
    }
    if (response.status !== 200) {
      return yield* unexpected(response, organization, EXPORT_SCOPES)
    }
    return withoutDefaultSettings(
      yield* HttpClientResponse.schemaBodyJson(ConfigExport)(response),
    )
  }).pipe(
    Effect.scoped,
    Effect.catchTags({
      HttpClientError: transportErrors.HttpClientError,
      SchemaError: transportErrors.SchemaError,
    }),
  )

const SECTION_SCOPES = {
  meter: 'meters:write',
  benefit: 'benefits:write',
  product: 'products:write',
} as const

const rejected = (
  response: HttpClientResponse.HttpClientResponse,
  assignments: ReadonlyArray<ExternalIdAssignment>,
) =>
  HttpClientResponse.schemaBodyJson(ValidationErrors)(response).pipe(
    Effect.map(
      ({ detail }) =>
        new BillingConfigError({
          message: 'Could not save the external IDs',
          hint: detail
            .map(({ loc, msg }) => {
              const assignment =
                typeof loc[2] === 'number' ? assignments[loc[2]] : undefined
              return assignment
                ? `${assignment.external_id} (${assignment.resource} ${assignment.name}): ${msg}`
                : msg
            })
            .join(' '),
        }),
    ),
    Effect.orElseSucceed(
      () =>
        new BillingConfigError({ message: 'Could not save the external IDs' }),
    ),
  )

const enableConfig = (
  clients: Clients,
  organization: ActiveOrganization,
  assignments: ReadonlyArray<ExternalIdAssignment> = [],
) =>
  Effect.gen(function* () {
    const request = yield* HttpClientRequest.post(
      yield* apiUrl(organization.environment, '/config/init'),
    ).pipe(
      withOrganization(organization.id),
      HttpClientRequest.bodyJson({
        external_ids: assignments.map(({ resource, id, external_id }) => ({
          resource,
          id,
          external_id,
        })),
      }),
    )
    const response = yield* clients[organization.environment].execute(request)
    if (response.status === 422) {
      return yield* yield* rejected(response, assignments)
    }
    if (response.status === 409) {
      const unsupported = yield* unsupportedResources(response, organization)
      if (unsupported._tag === 'Some') return yield* unsupported.value
    }
    if (response.status !== 204) {
      return yield* unexpected(response, organization, [
        'organizations:write',
        ...new Set(assignments.map(({ resource }) => SECTION_SCOPES[resource])),
      ])
    }
  }).pipe(
    Effect.scoped,
    Effect.catchTags({
      HttpClientError: transportErrors.HttpClientError,
      HttpBodyError: transportErrors.HttpBodyError,
    }),
  )

const count = (document: ConfigDocument, section: string) => {
  const entries = document[section]
  return Array.isArray(entries) ? entries.length : 0
}

const display = (path: string) => relative(process.cwd(), path) || '.'

const RESOURCES = [
  ['products', 'product', 'product'],
  ['meters', 'meter', 'meter'],
  ['benefits', 'benefit', 'benefit'],
  ['custom_fields', 'custom_field', 'custom field'],
] as const

const remoteResources = ({ config, skipped }: ConfigExport) =>
  RESOURCES.flatMap(([section, kind, noun]) => {
    const unexported = skipped.filter(
      ({ resource, reason }) => reason !== 'archived' && resource === kind,
    ).length
    const total = count(config, section) + unexported
    return total === 0 ? [] : [plural(total, noun)]
  })

export const findDefaultConfig = (
  fs: FileSystem.FileSystem,
  directory: string,
) =>
  Effect.gen(function* () {
    for (const language of LANGUAGES) {
      for (const name of language.defaultFiles) {
        const path = join(directory, name)
        if (yield* exists(fs, path)) return { path, language }
      }
    }
    return undefined
  })

const resolveTarget = (fs: FileSystem.FileSystem, target: InitTarget) =>
  Effect.gen(function* () {
    if (target.file !== undefined) {
      const language = writableLanguageOf(target.file)
      if (language === undefined) {
        return yield* new BillingConfigError({
          message: `${target.file} is not a file init can write`,
          hint: `Use a ${LANGUAGES.map(({ extension }) => extension).join(', ')} path.`,
        })
      }
      if (target.format !== undefined && target.format !== language.format) {
        return yield* new BillingConfigError({
          message: `${target.file} is a ${language.extension} file, but --format is ${target.format}`,
          hint: 'Drop --format or change the file extension.',
        })
      }
      return { path: resolve(target.file), language }
    }
    const existing = yield* findDefaultConfig(fs, target.directory)
    if (existing !== undefined) return existing
    const language =
      target.format !== undefined
        ? languageFor(target.format)
        : ((yield* projectsAt(fs, target.directory))[0]?.language ??
          languageFor('json'))
    return {
      path: join(target.directory, language.defaultFiles[0]!),
      language,
    }
  })

export const writeConfig = (
  fs: FileSystem.FileSystem,
  path: string,
  content: string,
) =>
  fs.makeDirectory(dirname(resolve(path)), { recursive: true }).pipe(
    Effect.andThen(fs.writeFileString(path, content)),
    Effect.mapError(
      (error) =>
        new BillingConfigError({
          message: `Could not write ${display(path)}`,
          hint:
            error.cause instanceof Error ? error.cause.message : error.message,
        }),
    ),
  )

const packageToInstall = (
  fs: FileSystem.FileSystem,
  language: Language,
  path: string,
) =>
  Effect.gen(function* () {
    const none = { install: undefined, installDirectory: undefined }
    const { installer } = language
    if (installer === undefined) return none
    const root = yield* projectRootFor(fs, dirname(path), language)
    if (root === undefined || (yield* installer.installed(fs, root))) {
      return none
    }
    return {
      install: yield* installer.command(fs, root),
      installDirectory: root,
    }
  })

const keep = (
  fs: FileSystem.FileSystem,
  clients: Clients,
  organization: ActiveOrganization,
  path: string,
  language: Language,
  org: string | undefined,
) =>
  Effect.gen(function* () {
    const target = { file: display(path), org }
    const exported = yield* exportConfig(clients, organization)
    const remote = remoteResources(exported)
    if (remote.length > 0) {
      return yield* new BillingConfigError({
        message: `${target.file} already exists and ${organization.name} already has ${remote.join(', ')}`,
        hint: exported.enabled
          ? `Run ${configCommand('validate', target)} to compare ${target.file} with ${organization.name}.`
          : importCatalogHint(organization),
      })
    }
    if (exported.enabled) {
      return yield* new BillingConfigError({
        message: `${target.file} already exists and config is already on for ${organization.name}`,
        hint: `Run ${configCommand('draft', target)} to save ${target.file} to the draft.`,
      })
    }
    const config = yield* loader(fs)(path)
    yield* pinnedApiVersion(config)
    yield* enableConfig(clients, organization)
    const drafted = yield* apply(clients)(config, organization)
    if (drafted.status !== 'applied') {
      return yield* new BillingConfigError({
        message: `Config is on for ${organization.name}, but ${target.file} was not saved to the draft`,
        hint: `Run ${configCommand('validate', target)} to see what to fix, then ${configCommand('draft', target)}.`,
      })
    }
    return {
      status: 'kept',
      file: target.file,
      format: language.format,
      skipped: exported.skipped.filter(({ reason }) => reason !== 'archived'),
      already_enabled: false,
      drafted: drafted.entries,
      ...(yield* packageToInstall(fs, language, path)),
    } satisfies Prepared
  })

export type NameResources<E, R> = (
  resources: ReadonlyArray<Unkeyed>,
  catalog: ConfigExport,
) => Effect.Effect<ReadonlyArray<ExternalIdAssignment>, E, R>

const prepare =
  (fs: FileSystem.FileSystem, clients: Clients) =>
  <E, R>(
    organization: ActiveOrganization,
    target: InitTarget,
    name: NameResources<E, R>,
  ) =>
    Effect.gen(function* () {
      const { path, language } = yield* resolveTarget(fs, target)
      if (yield* exists(fs, path)) {
        return yield* keep(
          fs,
          clients,
          organization,
          path,
          language,
          target.org,
        )
      }
      let exported = yield* exportConfig(clients, organization)
      const alreadyEnabled = exported.enabled
      const keyed = yield* name(
        unkeyed(exported.config, exported.skipped),
        exported,
      )
      if (!alreadyEnabled || keyed.length > 0) {
        yield* enableConfig(clients, organization, keyed)
      }
      if (keyed.length > 0) {
        exported = yield* exportConfig(clients, organization)
      }
      const content = yield* language
        .render(exported.config)
        .pipe(
          Effect.mapError(
            advised(
              'Run polar update and try again, or pass --format json to create a JSON config instead.',
            ),
          ),
        )
      yield* writeConfig(fs, path, content)
      return {
        status: 'written',
        file: display(path),
        format: language.format,
        imported: {
          meters: count(exported.config, 'meters'),
          benefits: count(exported.config, 'benefits'),
          products: count(exported.config, 'products'),
        },
        keyed,
        skipped: exported.skipped.filter(({ reason }) => reason !== 'archived'),
        already_enabled: alreadyEnabled,
        ...(yield* packageToInstall(fs, language, path)),
      } satisfies Prepared
    })

const typesFor = (fs: FileSystem.FileSystem, file: string) =>
  declareTypes(fs, resolve(file)).pipe(
    Effect.map((types) =>
      types === undefined ? {} : { types: display(types) },
    ),
    Effect.orElseSucceed(() => ({})),
  )

export const init =
  (fs: FileSystem.FileSystem, clients: Clients) =>
  <E, R>(
    organization: ActiveOrganization,
    target: InitTarget,
    name: NameResources<E, R>,
  ) =>
    prepare(fs, clients)(organization, target, name).pipe(
      Effect.flatMap((prepared) =>
        Effect.map(typesFor(fs, prepared.file), (types): Prepared => ({
          ...prepared,
          ...types,
        })),
      ),
    )
