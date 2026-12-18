// Generated from orders:create (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import {
  fields,
  data,
  mergeInput,
  jsonFlag,
  nullableStringFlag,
} from '../inputs'

type Body = NonNullable<Parameters<Polar['orders']['create']>[0]>

export const command = Command.make(
  'create',
  {
    fields,
    data,
    input: {
      custom_field_data: jsonFlag('custom-field-data').pipe(
        Flag.optional,
        Flag.withDescription(
          'Key-value object storing custom field values. JSON: {"<key>": string | integer | boolean | null}',
        ),
      ),
      metadata: jsonFlag('metadata').pipe(
        Flag.optional,
        Flag.withDescription(
          'Key-value object allowing you to store additional information. JSON: {"<key>": string | integer | number | boolean}',
        ),
      ),
      organization_id: nullableStringFlag('organization-id').pipe(
        Flag.withAlias('org'),
        Flag.optional,
        Flag.withDescription(
          'The ID of the organization the order belongs to. The customer and product must belong to this organization. Defaults to the active organization.',
        ),
      ),
      currency: nullableStringFlag('currency').pipe(
        Flag.optional,
        Flag.withDescription(
          "The currency to charge in (ISO 4217, lowercase, e.g. `usd`). Defaults to the organization's default currency; specify it to force a different one, or when the product isn't priced in the organization's default currency.",
        ),
      ),
      amount: Flag.Int('amount').pipe(
        Flag.optional,
        Flag.withDescription(
          "A custom amount to charge, in the smallest currency unit. Overrides the product's price; defaults to the product's configured price (0 for free products). A positive amount must be at least the currency's minimum. Can't be combined with `units`.",
        ),
      ),
      units: Flag.Int('units').pipe(
        Flag.optional,
        Flag.withDescription(
          "The number of units to charge for. Required when the product has unit-based pricing, and rejected otherwise. The amount comes from the price's tiers. Can't be combined with `amount`.",
        ),
      ),
      description: nullableStringFlag('description').pipe(
        Flag.optional,
        Flag.withDescription(
          "A custom description for the order's line item, shown on the invoice and receipt (e.g. `5,000 tokens`). Defaults to the product name.",
        ),
      ),
      customer_id: Flag.String('customer-id').pipe(
        Flag.optional,
        Flag.withDescription(
          "The ID of the customer the order is for. Must belong to the order's organization.",
        ),
      ),
      product_id: Flag.String('product-id').pipe(
        Flag.optional,
        Flag.withDescription(
          "The ID of the one-time product to charge for. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.",
        ),
      ),
      external_customer_id: Flag.String('external-customer-id').pipe(
        Flag.optional,
        Flag.withDescription(
          "The ID of the customer in your system the order is for. Must belong to the order's organization.",
        ),
      ),
      external_product_id: Flag.String('external-product-id').pipe(
        Flag.optional,
        Flag.withDescription(
          "The ID of the one-time product in your system to charge for. Resolves to the current version of the product. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.",
        ),
      ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const { organization_id: organizationId, ...body } = mergeInput<Body>(
        config.data,
        {
          custom_field_data: config.input.custom_field_data,
          metadata: config.input.metadata,
          organization_id: config.input.organization_id,
          currency: config.input.currency,
          amount: config.input.amount,
          units: config.input.units,
          description: config.input.description,
          customer_id: config.input.customer_id,
          product_id: config.input.product_id,
          external_customer_id: config.input.external_customer_id,
          external_product_id: config.input.external_product_id,
        },
      )
      yield* api.execute({
        operationId: 'orders:create',
        apiVersion: '2027-01',
        method: 'POST',
        requiresConfirmation: false,
        confirm: false,
        organizationId,
        fields: config.fields,
        invoke: (client) => client.orders.create(body),
      })
    }),
).pipe(
  Command.withDescription(
    'Create a draft order for an off-session charge against a saved payment',
  ),
)
