import { Effect, Schema } from 'effect'
import {
  type HttpClientError,
  HttpClientRequest,
  HttpClientResponse,
} from 'effect/http'
import type { ActiveOrganization, PolarEnvironment } from '@/schemas/Auth'
import {
  ApiError,
  type AppliedEntry,
  BillingConfigError,
  type ConfigResource,
  type EntryResult,
  type LoadedConfig,
  type Removal,
  type SettingsResult,
} from '@/schemas/BillingConfig'
import {
  apiUrl,
  CONFIG_SCHEMA_URL,
  describeApiFailure,
  withOrganization,
} from '@/services/api'
import type { ApiClient } from '@/services/client'
import { isSet, name as label, record } from '@/utils/billing-config/describe'
import { versionKey } from '@/utils/billing-config/versions'

export type Clients = Record<PolarEnvironment, ApiClient>

export interface CatalogOptions {
  readonly name?: string | undefined
  readonly catalogId?: string | undefined
}

const unsupportedApiVersion = (config: LoadedConfig, version: string) =>
  new BillingConfigError({
    message: `${config.file} asks for API version ${label(version)}, which Polar does not support`,
    hint: `Set "$schema" to "${CONFIG_SCHEMA_URL}".`,
  })

export const pinnedApiVersion = (config: LoadedConfig) =>
  Effect.gen(function* () {
    const schema = record(config.input)?.['$schema']
    if (typeof schema !== 'string' || !URL.canParse(schema)) return undefined
    const url = new URL(schema)
    const version = url.searchParams.get('version')
    if (!url.pathname.endsWith('/config/schema') || !version) return undefined
    if (!/^\d{4}-\d{2}$/.test(version)) {
      return yield* unsupportedApiVersion(config, version)
    }
    return version
  })

const requestBody = (input: unknown, { name }: CatalogOptions) =>
  typeof input === 'object' && input !== null && !Array.isArray(input)
    ? {
        ...Object.fromEntries(
          Object.entries(input).filter(([key]) => key !== '$schema'),
        ),
        ...(name !== undefined && { catalog_name: name }),
      }
    : input

export const post = (
  clients: Clients,
  path: string,
  config: LoadedConfig,
  organization: ActiveOrganization,
  options: CatalogOptions = {},
) =>
  Effect.gen(function* () {
    const version = yield* pinnedApiVersion(config)
    const request = yield* HttpClientRequest.post(
      yield* apiUrl(organization.environment, path),
    ).pipe(
      withOrganization(organization.id),
      HttpClientRequest.setHeaders(
        version === undefined ? {} : { 'Polar-Version': version },
      ),
      HttpClientRequest.bodyJson(requestBody(config.input, options)),
    )
    const response = yield* clients[organization.environment].execute(request)
    const rejectedByVersion = response.headers['polar-version'] === undefined
    if (response.status === 404 && version !== undefined && rejectedByVersion) {
      return yield* unsupportedApiVersion(config, version)
    }
    return response
  })

export const errorName = (response: HttpClientResponse.HttpClientResponse) =>
  HttpClientResponse.schemaBodyJson(ApiError)(response).pipe(
    Effect.map(({ error }) => error),
    Effect.orElseSucceed(() => undefined),
  )

export const SECTIONS = {
  meter: 'meters',
  custom_field: 'custom_fields',
  benefit: 'benefits',
  product: 'products',
} as const satisfies Record<typeof ConfigResource.Type, string>

// The server reports settings changes by dotted path, like `payments.currency`
const settingsEntries = (
  settings: typeof SettingsResult.Type | null | undefined,
): AppliedEntry[] => {
  if (!settings) return []
  const groups = new Map<string, AppliedEntry['diff'][number][]>()
  for (const change of settings.diff ?? []) {
    const [group = '', ...field] = change.field.split('.')
    groups.set(group, [
      ...(groups.get(group) ?? []),
      { ...change, field: field.join('.') },
    ])
  }
  if (groups.size === 0) {
    return [
      {
        section: 'settings',
        id: 'settings',
        action: settings.action,
        diff: [],
      },
    ]
  }
  return [...groups].map(([id, diff]) => ({
    section: 'settings',
    id,
    action: 'updated',
    diff,
  }))
}

// A deprecated resource is still listed in `changes`, its removal replaces that entry
export const entries = (
  results: ReadonlyArray<typeof EntryResult.Type>,
  settings?: typeof SettingsResult.Type | null,
  removed: ReadonlyArray<typeof Removal.Type> = [],
) => [
  ...settingsEntries(settings),
  ...results
    .filter(
      (entry) =>
        !removed.some(
          (removal) =>
            removal.resource === entry.resource &&
            removal.external_id === entry.external_id,
        ),
    )
    .map((entry): AppliedEntry => ({
      section: SECTIONS[entry.resource],
      id: entry.external_id,
      action: entry.action,
      diff: entry.diff ?? [],
    })),
  ...removed.map((removal): AppliedEntry => ({
    section: SECTIONS[removal.resource],
    id: removal.external_id,
    action: 'removed',
    reason: removal.reason,
    diff: [],
  })),
]

const OrganizationCurrency = Schema.Struct({
  default_presentment_currency: Schema.String,
})

const lacksCurrency = (price: unknown) => {
  const fields = record(price)
  return fields !== undefined && !isSet(fields['price_currency'])
}

const priceChanges = (entry: AppliedEntry) =>
  entry.section === 'products'
    ? entry.diff.filter(({ field }) => field === 'prices')
    : []

const withCurrency = (prices: unknown, currency: string) =>
  Array.isArray(prices)
    ? prices.map((price) =>
        lacksCurrency(price)
          ? { ...record(price), price_currency: currency }
          : price,
      )
    : prices

const organizationCurrency = (
  clients: Clients,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const response = yield* clients[organization.environment].get(
      yield* apiUrl(
        organization.environment,
        `/organizations/${organization.id}`,
      ),
    )
    const body =
      yield* HttpClientResponse.schemaBodyJson(OrganizationCurrency)(response)
    return body.default_presentment_currency
  }).pipe(Effect.orElseSucceed(() => undefined))

const EventNames = Schema.Struct({
  items: Schema.Array(Schema.Struct({ name: Schema.String })),
  pagination: Schema.Struct({ max_page: Schema.Finite }),
})

const MAXIMUM_EVENT_NAME_PAGES = 10

const eventNamesPage = (
  clients: Clients,
  organization: ActiveOrganization,
  page: number,
) =>
  Effect.gen(function* () {
    const response = yield* clients[organization.environment].get(
      yield* apiUrl(
        organization.environment,
        `/events/names?organization_id=${organization.id}&source=user&limit=100&page=${page}`,
      ),
    )
    return yield* HttpClientResponse.schemaBodyJson(EventNames)(response)
  })

export const eventNames = (
  clients: Clients,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const first = yield* eventNamesPage(clients, organization, 1)
    const pages = Math.min(first.pagination.max_page, MAXIMUM_EVENT_NAME_PAGES)
    const rest = yield* Effect.forEach(
      Array.from({ length: Math.max(pages - 1, 0) }, (_, index) => index + 2),
      (page) => eventNamesPage(clients, organization, page),
      { concurrency: 4 },
    )
    return [first, ...rest].flatMap(({ items }) =>
      items.map(({ name }) => name),
    )
  }).pipe(Effect.orElseSucceed((): ReadonlyArray<string> => []))

const ExternalIds = Schema.Struct({
  items: Schema.Array(
    Schema.Struct({
      id: Schema.String,
      external_id: Schema.optional(Schema.NullOr(Schema.String)),
    }),
  ),
})

const EXTERNAL_IDS_PER_PAGE = 100

// The external_id and catalog_status filters exist from API version 2027-01 on; older versions ignore them
const liveIdsPage = (
  clients: Clients,
  organization: ActiveOrganization,
  section: string,
  externalIds: ReadonlyArray<string>,
) =>
  Effect.gen(function* () {
    const request = HttpClientRequest.get(
      yield* apiUrl(organization.environment, `/${section}/`),
      {
        headers: { 'Polar-Version': '2027-01' },
        urlParams: [
          ['organization_id', organization.id],
          ['catalog_status', 'live'],
          ['limit', EXTERNAL_IDS_PER_PAGE],
          ...externalIds.map((id) => ['external_id', id] as const),
        ],
      },
    )
    const response = yield* clients[organization.environment].execute(request)
    const { items } =
      yield* HttpClientResponse.schemaBodyJson(ExternalIds)(response)
    return items.flatMap(({ id, external_id }) =>
      external_id && externalIds.includes(external_id)
        ? [[versionKey({ section, id: external_id }), id] as const]
        : [],
    )
  }).pipe(
    Effect.orElseSucceed((): ReadonlyArray<readonly [string, string]> => []),
  )

const externalIdPages = (
  wanted: ReadonlyArray<Pick<AppliedEntry, 'section' | 'id'>>,
) => {
  const sections = new Map<string, ReadonlyArray<string>>()
  for (const { section, id } of wanted) {
    sections.set(section, [...(sections.get(section) ?? []), id])
  }
  return [...sections].flatMap(([section, ids]) =>
    Array.from(
      { length: Math.ceil(ids.length / EXTERNAL_IDS_PER_PAGE) },
      (_, page) => ({
        section,
        externalIds: ids.slice(
          page * EXTERNAL_IDS_PER_PAGE,
          (page + 1) * EXTERNAL_IDS_PER_PAGE,
        ),
      }),
    ),
  )
}

export const currentIds = (
  clients: Clients,
  organization: ActiveOrganization,
  wanted: ReadonlyArray<Pick<AppliedEntry, 'section' | 'id'>>,
) =>
  Effect.gen(function* () {
    const found = yield* Effect.forEach(
      externalIdPages(wanted),
      ({ section, externalIds }) =>
        liveIdsPage(clients, organization, section, externalIds),
      { concurrency: 3 },
    )
    return new Map(found.flat())
  })

// A planned price without a currency is shown in the organization's default one
export const withDefaultCurrency = (
  clients: Clients,
  organization: ActiveOrganization,
  planned: ReadonlyArray<AppliedEntry>,
) =>
  Effect.gen(function* () {
    const missing = planned.some((entry) =>
      priceChanges(entry).some(({ before, after }) =>
        [before, after].some(
          (prices) => Array.isArray(prices) && prices.some(lacksCurrency),
        ),
      ),
    )
    if (!missing) return planned
    const currency = yield* organizationCurrency(clients, organization)
    if (currency === undefined) return planned
    return planned.map((entry) =>
      priceChanges(entry).length === 0
        ? entry
        : {
            ...entry,
            diff: entry.diff.map((change) =>
              change.field === 'prices'
                ? {
                    ...change,
                    before: withCurrency(change.before, currency),
                    after: withCurrency(change.after, currency),
                  }
                : change,
            ),
          },
    )
  })

export const importCatalogHint = (organization: ActiveOrganization) =>
  `Move your config file aside and run polar config init --org ${organization.id} to import ${organization.name}'s catalog into a new file, then bring your changes over.`

// Polar errors carry a `detail`, OAuth2 scope errors an `error_description`
const Refusal = Schema.Struct({
  error: Schema.optional(Schema.String),
  detail: Schema.optional(Schema.Unknown),
  error_description: Schema.optional(Schema.String),
})

const refusal = (response: HttpClientResponse.HttpClientResponse) =>
  HttpClientResponse.schemaBodyJson(Refusal)(response).pipe(
    Effect.orElseSucceed((): typeof Refusal.Type => ({})),
  )

// The API names the scopes that grant access in WWW-Authenticate, any one of them is enough
const grantingScopes = (response: HttpClientResponse.HttpClientResponse) =>
  response.headers['www-authenticate']
    ?.match(/scope="([^"]*)"/)?.[1]
    ?.split(' ')
    .filter((scope) => scope !== '') ?? []

const scopeHint = (scopes: ReadonlyArray<string>) => {
  if (scopes.length === 0) return undefined
  return scopes.length === 1
    ? `The token needs the ${scopes[0]} scope.`
    : `The token needs one of the ${scopes.join(', ')} scopes.`
}

const forbidden = (
  response: HttpClientResponse.HttpClientResponse,
  { error, detail, error_description }: typeof Refusal.Type,
  organization: ActiveOrganization,
) => {
  const scopes = grantingScopes(response)
  if (error === 'insufficient_scope' || scopes.length > 0) {
    return new BillingConfigError({
      message:
        error_description ??
        `The token is missing a scope needed for ${organization.name}`,
      hint: scopeHint(scopes),
    })
  }
  const message =
    typeof detail === 'string' && detail !== '' ? detail : error_description
  return new BillingConfigError({
    message: message ?? `You do not have access to ${organization.name}`,
  })
}

export const unexpected = (
  response: HttpClientResponse.HttpClientResponse,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const body = yield* refusal(response)
    const { error } = body
    if (response.status === 409) {
      return yield* new BillingConfigError({
        message: 'Another request changed this config at the same time',
        hint: 'Run the command again.',
      })
    }
    if (response.status === 403 && error === 'ConfigAsCodeNotEnabled') {
      return yield* new BillingConfigError({
        message: `Config is not enabled for ${organization.name}`,
        hint: `Run polar config init --org ${organization.id} to turn it on. If the organization already has a catalog, move your config file aside and run init again to import it.`,
      })
    }
    if (response.status === 403) {
      return yield* forbidden(response, body, organization)
    }
    if (response.status === 404) {
      return yield* new BillingConfigError({
        message: `Config commands are not available in ${organization.environment} yet`,
        hint: 'The API is still rolling out. Try again later.',
      })
    }
    const { message, hint } = describeApiFailure(
      response.status,
      organization.environment,
    )
    return yield* new BillingConfigError({ message, hint })
  })

export const transportErrors = {
  HttpClientError: (error: HttpClientError.HttpClientError) =>
    new BillingConfigError({
      message: 'Could not reach the Polar API',
      hint: error.message,
    }),
  HttpBodyError: () =>
    new BillingConfigError({ message: 'Could not encode the config' }),
  SchemaError: () =>
    new BillingConfigError({ message: 'Unexpected response from the API' }),
}
