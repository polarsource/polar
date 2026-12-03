// Generated from organizations:list_embed_hosts (2027-01). Do not edit.
import { Effect } from 'effect'
import { Argument, Command } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { fields, org } from '../inputs'

export const command = Command.make(
  'list_embed_hosts',
  {
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      yield* api.execute({
        operationId: 'organizations:list_embed_hosts',
        apiVersion: '2027-01',
        method: 'GET',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) => client.organizations.listEmbedHosts(config.path.id),
      })
    }),
).pipe(
  Command.withDescription(
    "List the hosts allowed to embed an organization's checkout. (preview, API 2027-01)",
  ),
)
