import { Effect } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  BillingConfigError,
  CatalogList,
  Migration,
  MigrationList,
  MigrationPreview,
} from '@/schemas/BillingConfig'
import { apiUrl, withOrganization } from '@/services/api'
import {
  type Clients,
  errorName,
  transportErrors,
  unexpected,
} from '@/services/billing-config/api'

// Catalog migrations are part of the API from this version on
const API_VERSION = { 'Polar-Version': '2027-01' }

const refused = (
  response: HttpClientResponse.HttpClientResponse,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const error = response.status === 409 ? yield* errorName(response) : null
    if (error === 'CatalogMigrationRunning') {
      return yield* new BillingConfigError({
        message: `A migration is already running for ${organization.name}`,
        hint: 'Run polar config migrations to list the latest migrations and check their progress.',
      })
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

export const previewMigration =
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

const outdated = (clients: Clients, organization: ActiveOrganization) =>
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

export const migrations =
  (clients: Clients) => (organization: ActiveOrganization, limit: number) =>
    Effect.all(
      {
        migrations: list(clients, organization, limit),
        outdated: outdated(clients, organization),
        catalogs: versions(clients, organization),
      },
      { concurrency: 'unbounded' },
    ).pipe(Effect.scoped, Effect.catchTags(responseErrors))
