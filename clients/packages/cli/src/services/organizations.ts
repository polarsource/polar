import { Context, Effect, Layer } from 'effect'
import {
  AuthError,
  orgCommand,
  type ActiveOrganization,
  type OrganizationSelection,
  type PolarEnvironment,
} from '@/schemas/Auth'
import { Auth } from '@/services/auth'
import { CLIConfig } from '@/services/config'
import { Polar } from '@/services/polar'
import { hideName } from '@/utils/usage'

export class Organizations extends Context.Service<
  Organizations,
  {
    list: (
      environment: PolarEnvironment,
    ) => Effect.Effect<ActiveOrganization[], AuthError>
    listAll: Effect.Effect<ActiveOrganization[], AuthError>
    selected: Effect.Effect<OrganizationSelection | undefined, AuthError>
    select: (selection: OrganizationSelection) => Effect.Effect<void, AuthError>
    resolve: (
      id?: string,
      environment?: PolarEnvironment,
    ) => Effect.Effect<ActiveOrganization, AuthError>
  }
>()('Organizations') {
  static readonly make = Effect.gen(function* () {
    const polar = yield* Polar
    const auth = yield* Auth
    const config = yield* CLIConfig
    const list = Effect.fn('Organizations.list')(function* (
      environment: PolarEnvironment,
    ) {
      const organizations: ActiveOrganization[] = []
      let page = 1
      while (true) {
        const response = yield* polar.use(
          (client) => client.organizations.list({ page, limit: 100 }),
          environment,
        )
        organizations.push(
          ...response.items.map((organization) =>
            activeOrganization(organization, environment),
          ),
        )
        if (page >= response.pagination.max_page) break
        page++
      }
      return organizations
    })
    const listAll = Effect.gen(function* () {
      const organizations: ActiveOrganization[] = []
      for (const environment of yield* auth.environments) {
        organizations.push(...(yield* list(environment)))
      }
      return organizations
    }).pipe(Effect.withSpan('Organizations.listAll'))
    const get = (id: string, environment: PolarEnvironment) =>
      Effect.map(
        polar.use((client) => client.organizations.get(id), environment, {
          organizationId: id,
        }),
        (organization) => activeOrganization(organization, environment),
      )
    const getBySlug = (slug: string, environment: PolarEnvironment) =>
      Effect.gen(function* () {
        const response = yield* polar.use(
          (client) => client.organizations.list({ slug, limit: 1 }),
          environment,
        )
        const organization = response.items[0]
        if (organization === undefined) {
          return yield* new AuthError({
            message: `No organization with the slug ${slug} in ${environment}.`,
          })
        }
        return activeOrganization(organization, environment)
      })
    const find = (reference: string, environment?: PolarEnvironment) =>
      Effect.gen(function* () {
        const lookup = isUuid(reference) ? get : getBySlug
        if (environment !== undefined)
          return yield* lookup(reference, environment)
        const available = yield* auth.environments
        if (available.length === 0) {
          return yield* new AuthError({
            message:
              'Not logged in. Run polar auth login or set POLAR_ACCESS_TOKEN.',
          })
        }
        if (available.length === 1)
          return yield* lookup(reference, available[0]!)
        const matches: ActiveOrganization[] = []
        for (const environment of available) {
          const found = yield* lookup(reference, environment).pipe(
            Effect.orElseSucceed(() => undefined),
          )
          if (found === undefined) continue
          if (isUuid(reference)) return found
          matches.push(found)
        }
        if (matches.length === 1) return matches[0]!
        if (matches.length > 1) {
          return yield* new AuthError({
            message: `${reference} is an organization in ${matches.map((match) => match.environment).join(' and ')}. Pass its ID instead; polar auth list shows it.`,
          })
        }
        return yield* new AuthError({
          message: `Organization ${reference} is missing or inaccessible in ${available.join(' and ')}. Check --org or run polar auth list.`,
        })
      })
    return Organizations.of({
      list,
      listAll,
      selected: Effect.gen(function* () {
        if (yield* auth.override) return undefined
        return yield* config.getActiveOrganization
      }).pipe(Effect.withSpan('Organizations.selected')),
      select: Effect.fn('Organizations.select')(function* (
        selection: OrganizationSelection,
      ) {
        if (yield* auth.override)
          return yield* new AuthError({
            message: 'Unset POLAR_ACCESS_TOKEN to manage saved sessions.',
          })
        yield* auth.resolve(selection.environment)
        yield* config.setActiveOrganization(selection)
      }),
      resolve: Effect.fn('Organizations.resolve')(
        function* (id?: string, environment?: PolarEnvironment) {
          if (id !== undefined) {
            if (id.trim() === '') {
              return yield* new AuthError({
                message: 'The organization is empty. Pass its ID or slug.',
              })
            }
            return yield* find(id, environment)
          }
          if (yield* auth.override) {
            const organizations = yield* listAll
            if (organizations.length === 1) return organizations[0]!
            return yield* new AuthError({
              message:
                'POLAR_ACCESS_TOKEN has no unique active organization. Supply --org <id> for an accessible organization.',
            })
          }
          const selection = yield* config.getActiveOrganization
          if (!selection) {
            return yield* new AuthError({
              message: `No active organization. Run polar auth list to see yours, then ${orgCommand} <id> or pass --org <id>.`,
            })
          }
          return yield* get(selection.id, selection.environment).pipe(
            Effect.mapError((error) =>
              error.statusCode === 404
                ? new AuthError({
                    statusCode: 404,
                    message: `The selected organization is missing or inaccessible in ${selection.environment}. Run ${orgCommand} to pick another one.`,
                  })
                : error,
            ),
          )
        },
        Effect.tap(({ name }) => hideName(name)),
      ),
    })
  })

  static readonly layer = Layer.effect(this, this.make)
}

const activeOrganization = (
  organization: { id: string; slug: string | null } & (
    | { display_name: string }
    | { name: string }
  ),
  environment: PolarEnvironment,
): ActiveOrganization => ({
  id: organization.id,
  name:
    'display_name' in organization
      ? organization.display_name
      : organization.name,
  slug: organization.slug,
  environment,
})

const isUuid = (value: string) =>
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)
