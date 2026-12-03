// Generated from orders:update (2026-10). Do not edit.
import type { Polar } from '@polar-sh/sdk/2026-10'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import {
  fields,
  data,
  mergeInput,
  jsonFlag,
  nullableStringFlag,
  org,
} from '../inputs'

type Body = NonNullable<Parameters<Polar['orders']['update']>[1]>

export const command = Command.make(
  'update',
  {
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      billing_name: nullableStringFlag('billing-name').pipe(
        Flag.optional,
        Flag.withDescription(
          'The name of the customer that should appear on the invoice.',
        ),
      ),
      billing_address: jsonFlag('billing-address').pipe(
        Flag.optional,
        Flag.withDescription(
          'The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders. JSON: {"country": "AD" | "AE" | "AF" | "AG" | "AI" | ..., ...}',
        ),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const body = mergeInput<Body>(config.data, {
        billing_name: config.input.billing_name,
        billing_address: config.input.billing_address,
      })
      yield* api.execute({
        operationId: 'orders:update',
        method: 'PATCH',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) => client.orders.update(config.path.id, body),
      })
    }),
).pipe(Command.withDescription('Update an order.'))
