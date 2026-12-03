import { Effect } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import type { ActiveOrganization, AuthError } from '@/schemas/Auth'
import {
  BillingConfigError,
  Migration,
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
const POLL_INTERVAL = '1 second'
const POLL_ATTEMPTS = 30

const refused = (
  response: HttpClientResponse.HttpClientResponse,
  organization: ActiveOrganization,
) =>
  Effect.gen(function* () {
    const error = response.status === 409 ? yield* errorName(response) : null
    if (error === 'CatalogMigrationRunning') {
      return yield* new BillingConfigError({
        message: `A migration is already running for ${organization.name}`,
        hint: 'Wait for it to finish, then run the command again.',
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

const settled = (
  clients: Clients,
  organization: ActiveOrganization,
  migration: Migration,
  attempts: number,
): Effect.Effect<Migration, AuthError | BillingConfigError> =>
  migration.status === 'completed' || attempts === 0
    ? Effect.succeed(migration)
    : Effect.gen(function* () {
        yield* Effect.sleep(POLL_INTERVAL)
        const response = yield* clients[organization.environment].get(
          yield* apiUrl(
            organization.environment,
            `/catalogs/migrations/${migration.id}`,
          ),
          { headers: API_VERSION },
        )
        if (response.status !== 200) {
          return yield* refused(response, organization)
        }
        const latest =
          yield* HttpClientResponse.schemaBodyJson(Migration)(response)
        return yield* settled(clients, organization, latest, attempts - 1)
      }).pipe(Effect.scoped, Effect.catchTags(responseErrors))

// Starts the migration and waits for it: a large one can still be running when this returns
export const migrate =
  (clients: Clients) =>
  (organization: ActiveOrganization, customerIds: ReadonlyArray<string>) =>
    Effect.gen(function* () {
      const response = yield* create(clients, organization, customerIds, false)
      if (response.status !== 201) return yield* refused(response, organization)
      const migration =
        yield* HttpClientResponse.schemaBodyJson(Migration)(response)
      return yield* settled(clients, organization, migration, POLL_ATTEMPTS)
    }).pipe(Effect.scoped, Effect.catchTags(requestErrors))
