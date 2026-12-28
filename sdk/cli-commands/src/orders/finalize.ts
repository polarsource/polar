// Generated from orders:finalize (2026-10). Do not edit.
import type { Polar } from '@polar-sh/sdk/2026-10'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import {
  confirm,
  fields,
  data,
  mergeInput,
  nullableStringFlag,
  org,
} from '../inputs'

type Body = NonNullable<Parameters<Polar['orders']['finalize']>[1]>

export const command = Command.make(
  'finalize',
  {
    confirm,
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      payment_method_id: nullableStringFlag('payment-method-id').pipe(
        Flag.optional,
        Flag.withDescription(
          "ID of the payment method to charge. Must belong to the order's customer. Falls back to the customer's default payment method when unset.",
        ),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const body = mergeInput<Body>(config.data, {
        payment_method_id: config.input.payment_method_id,
      })
      yield* api.execute({
        operationId: 'orders:finalize',
        method: 'POST',
        requiresConfirmation: true,
        confirm: config.confirm,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) => client.orders.finalize(config.path.id, body),
      })
    }),
).pipe(
  Command.withDescription(
    'Finalize a draft order and synchronously attempt an off-session charge.',
  ),
)
