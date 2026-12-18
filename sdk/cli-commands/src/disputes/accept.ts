// Generated from disputes:accept (2026-10). Do not edit.
import { Effect } from 'effect'
import { Argument, Command } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { confirm, fields, org } from '../inputs'

export const command = Command.make(
  'accept',
  {
    confirm,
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
        operationId: 'disputes:accept',
        method: 'POST',
        requiresConfirmation: true,
        confirm: config.confirm,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) => client.disputes.accept(config.path.id),
      })
    }),
).pipe(Command.withDescription('Accept a dispute, conceding the chargeback.'))
