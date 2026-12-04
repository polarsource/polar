// Generated from organization_domains:delete (2027-01). Do not edit.
import { Effect } from 'effect'
import { Argument, Command } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { confirm, org } from '../inputs'

export const command = Command.make(
  'delete',
  {
    confirm,
    org,
    path: {
      domain_id: Argument.String('domain_id'),
      id: Argument.String('id'),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      yield* api.execute({
        operationId: 'organization_domains:delete',
        apiVersion: '2027-01',
        method: 'DELETE',
        requiresConfirmation: true,
        confirm: config.confirm,
        organizationId: config.org,
        invoke: (client) =>
          client.organizationDomains.delete(
            config.path.domain_id,
            config.path.id,
          ),
      })
    }),
).pipe(
  Command.withDescription(
    'Remove a domain from an organization. (preview, API 2027-01)',
  ),
)
