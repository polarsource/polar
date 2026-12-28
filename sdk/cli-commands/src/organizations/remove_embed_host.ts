// Generated from organizations:remove_embed_host (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime, ApiCommandError } from '../runtime'
import { confirm, fields, data, mergeInput, missingFlags, org } from '../inputs'

type Query = NonNullable<
  Parameters<Polar['organizations']['removeEmbedHost']>[1]
>

export const command = Command.make(
  'remove_embed_host',
  {
    confirm,
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      host: Flag.String('host').pipe(
        Flag.optional,
        Flag.withDescription(
          'Required. The host to remove, as written on the list.',
        ),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const query = mergeInput<Query>(config.data, {
        host: config.input.host,
      })
      const missing = missingFlags(query, ['host'])
      if (missing.length > 0) {
        return yield* new ApiCommandError({
          message: `Missing required ${missing.length > 1 ? 'flags' : 'flag'} ${missing.join(', ')}`,
          hint: 'Example: polar organizations remove_embed_host <id> --host <host>',
        })
      }
      yield* api.execute({
        operationId: 'organizations:remove_embed_host',
        apiVersion: '2027-01',
        method: 'DELETE',
        requiresConfirmation: true,
        confirm: config.confirm,
        organizationId: config.org,
        fields: config.fields,
        preview: {
          fields: [],
          invoke: (client) =>
            client.organizations.listEmbedHosts(config.path.id),
        },
        invoke: (client) =>
          client.organizations.removeEmbedHost(config.path.id, query),
      })
    }),
).pipe(
  Command.withDescription(
    "Stop a host from embedding an organization's checkout. (preview, API 2027-01)",
  ),
)
