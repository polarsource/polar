import { Effect } from 'effect'
import { HttpClientResponse } from 'effect/http'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  type AppliedEntry,
  type LoadedConfig,
  type PlanResult,
  PlanResponse,
  ValidationErrors,
} from '@/schemas/BillingConfig'
import {
  type CatalogOptions,
  type Clients,
  currentIds,
  entries,
  post,
  requiredScopes,
  transportErrors,
  unexpected,
  withDefaultCurrency,
} from '@/services/billing-config/api'
import { issues } from '@/services/billing-config/issues'
import { withSuggestions } from '@/services/billing-config/suggest'
import {
  newVersionIssues,
  versionedEntries,
} from '@/utils/billing-config/versions'

// Publishing replaces a changed product, benefit or meter with a new version under a new ID
const newVersions = (
  clients: Clients,
  organization: ActiveOrganization,
  config: LoadedConfig,
  planned: ReadonlyArray<AppliedEntry>,
) =>
  Effect.gen(function* () {
    const versioned = versionedEntries(planned)
    if (versioned.length === 0) return []
    const ids = yield* currentIds(clients, organization, versioned)
    return newVersionIssues(config, versioned, ids)
  })

export const plan =
  (clients: Clients) =>
  (
    config: LoadedConfig,
    organization: ActiveOrganization,
    options: CatalogOptions = {},
  ) =>
    Effect.gen(function* () {
      const response = yield* post(
        clients,
        options.catalogId === undefined
          ? '/config/validate'
          : `/config/validate?catalog_id=${options.catalogId}`,
        config,
        organization,
        options,
      )
      if (response.status === 200) {
        const body =
          yield* HttpClientResponse.schemaBodyJson(PlanResponse)(response)
        const planned = entries(body.changes, body.settings, body.removed)
        const versionIssues =
          options.catalogId === undefined
            ? yield* newVersions(clients, organization, config, planned)
            : []
        return {
          entries: yield* withDefaultCurrency(clients, organization, planned),
          ...(body.catalog ? { catalog: body.catalog } : {}),
          issues: yield* withSuggestions(
            clients,
            organization,
            config,
            issues(config, [...body.issues, ...versionIssues]),
          ),
        } satisfies PlanResult
      }
      if (response.status === 422) {
        const { detail } =
          yield* HttpClientResponse.schemaBodyJson(ValidationErrors)(response)
        return {
          entries: [],
          issues: yield* withSuggestions(
            clients,
            organization,
            config,
            issues(config, detail),
          ),
        } satisfies PlanResult
      }
      return yield* unexpected(
        response,
        organization,
        requiredScopes(config, 'read'),
      )
    }).pipe(Effect.scoped, Effect.catchTags(transportErrors))
