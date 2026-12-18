import { Effect } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  BillingConfigError,
  CatalogList,
  Migration,
  MigrationList,
  MigrationPreview,
  OutdatedSubscriptionPage,
  OutdatedSummary,
} from '@/schemas/BillingConfig'
import { apiUrl, withOrganization } from '@/services/api'
import {
  type Clients,
  errorName,
  transportErrors,
  unexpected,
} from '@/services/billing-config/api'
import { catalogs } from '@/services/billing-config/publish'

// Catalog migrations are part of the API from this version on
const API_VERSION = { 'Polar-Version': '2027-01' }

const alreadyRunning = (organization: ActiveOrganization) =>
  new BillingConfigError({
    message: `A migration is already running for ${organization.name}`,
    hint: 'Run polar config migrations to list the latest migrations and check their progress.',
  })

const refused = (
  response: HttpClientResponse.HttpClientResponse,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const error = response.status === 409 ? yield* errorName(response) : null
    if (error === 'CatalogMigrationRunning') {
      return yield* alreadyRunning(organization)
    }
    if (error === 'NoLiveCatalog') {
      return yield* new BillingConfigError({
        message: `${organization.name} has no live catalog`,
        hint: 'Run polar config publish first.',
      })
    }
    return yield* unexpected(response, organization)
  })

const create = (
  clients: Clients,
  organization: ActiveOrganization,
  customerIds: ReadonlyArray<string>,
  dryRun: boolean,
) =>
  Effect.gen(function* () {
    const request = yield* HttpClientRequest.post(
      yield* apiUrl(organization.environment, '/catalogs/migrations/'),
    ).pipe(
      withOrganization(organization.id),
      HttpClientRequest.setHeaders(API_VERSION),
      HttpClientRequest.bodyJson({
        dry_run: dryRun,
        ...(customerIds.length > 0 && { customer_ids: customerIds }),
      }),
    )
    return yield* clients[organization.environment].execute(request)
  })

const responseErrors = {
  HttpClientError: transportErrors.HttpClientError,
  SchemaError: transportErrors.SchemaError,
}

const requestErrors = {
  ...responseErrors,
  HttpBodyError: transportErrors.HttpBodyError,
}

const previewMigration =
  (clients: Clients) =>
  (organization: ActiveOrganization, customerIds: ReadonlyArray<string>) =>
    Effect.gen(function* () {
      const response = yield* create(clients, organization, customerIds, true)
      if (response.status !== 200) return yield* refused(response, organization)
      return yield* HttpClientResponse.schemaBodyJson(MigrationPreview)(
        response,
      )
    }).pipe(Effect.scoped, Effect.catchTags(requestErrors))

// Starts the migration and returns without waiting: a large one takes a while
export const migrate =
  (clients: Clients) =>
  (organization: ActiveOrganization, customerIds: ReadonlyArray<string>) =>
    Effect.gen(function* () {
      const response = yield* create(clients, organization, customerIds, false)
      if (response.status !== 201) return yield* refused(response, organization)
      return yield* HttpClientResponse.schemaBodyJson(Migration)(response)
    }).pipe(Effect.scoped, Effect.catchTags(requestErrors))

const get = (
  clients: Clients,
  organization: ActiveOrganization,
  path: string,
  urlParams: Record<string, string | ReadonlyArray<string>> = {},
) =>
  Effect.gen(function* () {
    const url = yield* apiUrl(organization.environment, path)
    return yield* clients[organization.environment].get(url, {
      headers: { ...API_VERSION, 'Polar-Organization': organization.id },
      urlParams,
    })
  })

const list = (
  clients: Clients,
  organization: ActiveOrganization,
  limit: number,
) =>
  Effect.gen(function* () {
    const response = yield* get(
      clients,
      organization,
      '/catalogs/migrations/',
      {
        limit: String(limit),
      },
    )
    if (response.status !== 200) {
      return yield* unexpected(response, organization)
    }
    const { items } =
      yield* HttpClientResponse.schemaBodyJson(MigrationList)(response)
    return items
  })

const readOutdated = (clients: Clients, organization: ActiveOrganization) =>
  Effect.gen(function* () {
    const response = yield* get(clients, organization, '/catalogs/outdated')
    if (response.status === 409) return null
    if (response.status !== 200) {
      return yield* unexpected(response, organization)
    }
    return yield* HttpClientResponse.schemaBodyJson(MigrationPreview)(response)
  })

const versions = (clients: Clients, organization: ActiveOrganization) =>
  Effect.gen(function* () {
    const response = yield* get(clients, organization, '/catalogs/', {
      status: ['live', 'archived', 'draft'],
      limit: '100',
    })
    if (response.status !== 200) {
      return yield* unexpected(response, organization)
    }
    const { items } =
      yield* HttpClientResponse.schemaBodyJson(CatalogList)(response)
    return items
  })

export const outdated =
  (clients: Clients) => (organization: ActiveOrganization) =>
    readOutdated(clients, organization).pipe(
      Effect.scoped,
      Effect.catchTags(responseErrors),
    )

export const migrations =
  (clients: Clients) => (organization: ActiveOrganization, limit: number) =>
    Effect.all(
      {
        migrations: list(clients, organization, limit),
        outdated: readOutdated(clients, organization),
        catalogs: versions(clients, organization),
      },
      { concurrency: 'unbounded' },
    ).pipe(Effect.scoped, Effect.catchTags(responseErrors))

const summary = (clients: Clients, organization: ActiveOrganization) =>
  Effect.gen(function* () {
    const response = yield* get(clients, organization, '/catalogs/outdated')
    if (response.status !== 200) return yield* refused(response, organization)
    return yield* HttpClientResponse.schemaBodyJson(OutdatedSummary)(response)
  })

const subscriptionPage = (
  clients: Clients,
  organization: ActiveOrganization,
  outcome: string,
  page: number,
) =>
  Effect.gen(function* () {
    const response = yield* get(
      clients,
      organization,
      '/catalogs/outdated/subscriptions',
      { outcome, page: String(page), limit: '1' },
    )
    if (response.status !== 200) {
      return yield* unexpected(response, organization)
    }
    return yield* HttpClientResponse.schemaBodyJson(OutdatedSubscriptionPage)(
      response,
    )
  })

// The list is sorted by next renewal, so its first and last entries bound it
const renewals = (
  clients: Clients,
  organization: ActiveOrganization,
  outcome: string,
) =>
  Effect.gen(function* () {
    const first = yield* subscriptionPage(clients, organization, outcome, 1)
    const total = first.pagination.total_count
    const last =
      total > 1
        ? yield* subscriptionPage(clients, organization, outcome, total)
        : first
    const from = first.items[0]?.current_period_end
    const to = last.items[0]?.current_period_end
    return from && to ? { first: from, last: to } : null
  })

export const reviewMigration =
  (clients: Clients) =>
  (organization: ActiveOrganization, customerIds: ReadonlyArray<string>) =>
    Effect.gen(function* () {
      const { live } = yield* catalogs(clients)(organization)
      const version = live?.name ?? null
      if (customerIds.length > 0) {
        const preview = yield* previewMigration(clients)(
          organization,
          customerIds,
        )
        return {
          version,
          preview,
          items: [],
          takes_effect: null,
          canceling_ends: null,
        }
      }
      const [latest] = yield* list(clients, organization, 1)
      if (latest?.status === 'running') {
        return yield* alreadyRunning(organization)
      }
      const { items, ...preview } = yield* summary(clients, organization)
      const [takes_effect, canceling_ends] = yield* Effect.all(
        [
          preview.subscriptions_count > 0
            ? renewals(clients, organization, 'switch_at_renewal')
            : Effect.succeed(null),
          preview.canceling_subscriptions_count > 0
            ? renewals(clients, organization, 'canceling')
            : Effect.succeed(null),
        ],
        { concurrency: 'unbounded' },
      )
      return { version, preview, items, takes_effect, canceling_ends }
    }).pipe(Effect.scoped, Effect.catchTags(responseErrors))
