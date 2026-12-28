// Generated from organization_domains:create (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime, ApiCommandError } from '../runtime'
import { fields, data, mergeInput, missingFlags, org } from '../inputs'

type Body = NonNullable<Parameters<Polar['organizationDomains']['create']>[1]>

export const command = Command.make(
  'create',
  {
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      domain: Flag.String('domain').pipe(
        Flag.optional,
        Flag.withDescription('Required. Domain name, without scheme or path.'),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const body = mergeInput<Body>(config.data, {
        domain: config.input.domain,
      })
      const missing = missingFlags(body, ['domain'])
      if (missing.length > 0) {
        return yield* new ApiCommandError({
          message: `Missing required ${missing.length > 1 ? 'flags' : 'flag'} ${missing.join(', ')}`,
          hint: 'Example: polar organization_domains create <id> --domain example.com',
        })
      }
      yield* api.execute({
        operationId: 'organization_domains:create',
        apiVersion: '2027-01',
        method: 'POST',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) =>
          client.organizationDomains.create(config.path.id, body),
      })
    }),
).pipe(
  Command.withDescription(
    'Add a domain to an organization, pending verification. (preview, API 2027-01)',
  ),
)
