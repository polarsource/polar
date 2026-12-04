import { Effect } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  BillingConfigError,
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
        hint: 'Run polar config migrate --status to check progress.',
      })
    }
    if (error === 'NoLiveCatalog') {
      return yield* new BillingConfigError({
        message: `${organization.name} has no live catalog`,
        hint: 'Run polar config publish first.',
      })
    }
    return yield* unexpected(response, organization, ['subscriptions:write'])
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

export const migrations =
  (clients: Clients) => (organization: ActiveOrganization) =>
    Effect.gen(function* () {
      const url = yield* apiUrl(
        organization.environment,
        '/catalogs/migrations/',
      )
      const response = yield* clients[organization.environment].get(url, {
        headers: API_VERSION,
        urlParams: { organization_id: organization.id },
      })
      if (response.status !== 200) {
        return yield* unexpected(response, organization, ['catalogs:read'])
      }
      const { items } =
        yield* HttpClientResponse.schemaBodyJson(MigrationList)(response)
      return items
    }).pipe(Effect.scoped, Effect.catchTags(responseErrors))
