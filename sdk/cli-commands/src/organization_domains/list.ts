// Generated from organization_domains:list (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { fields, data, mergeInput, org } from '../inputs'

type Query = NonNullable<Parameters<Polar['organizationDomains']['list']>[1]>

export const command = Command.make(
  'list',
  {
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      page: Flag.Int('page').pipe(
        Flag.optional,
        Flag.withDescription('Page number, defaults to 1.'),
      ),
      limit: Flag.Int('limit').pipe(
        Flag.optional,
        Flag.withDescription('Size of a page, defaults to 10. Maximum is 100.'),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const query = mergeInput<Query>(config.data, {
        page: config.input.page,
        limit: config.input.limit,
      })
      yield* api.execute({
        operationId: 'organization_domains:list',
        apiVersion: '2027-01',
        method: 'GET',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) =>
          client.organizationDomains.list(config.path.id, query),
      })
    }),
).pipe(
  Command.withDescription(
    'List the domains of an organization, verified or pending. (preview, API 2027-01)',
  ),
)
