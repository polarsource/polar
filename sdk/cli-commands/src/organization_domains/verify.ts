// Generated from organization_domains:verify (2027-01). Do not edit.
import { Effect } from 'effect'
import { Argument, Command } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { fields, org } from '../inputs'

export const command = Command.make(
  'verify',
  {
    fields,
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
        operationId: 'organization_domains:verify',
        apiVersion: '2027-01',
        method: 'POST',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) =>
          client.organizationDomains.verify(
            config.path.domain_id,
            config.path.id,
          ),
      })
    }),
).pipe(
  Command.withDescription(
    'Verify a domain by looking up its DNS TXT record. (preview, API 2027-01)',
  ),
)
