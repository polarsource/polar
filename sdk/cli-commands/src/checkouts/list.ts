// Generated from checkouts:list (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { fields, data, mergeInput, nullableStringFlag } from '../inputs'

type Query = NonNullable<Parameters<Polar['checkouts']['list']>[0]>

export const command = Command.make(
  'list',
  {
    fields,
    data,
    input: {
      organization_id: Flag.String('organization-id')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.withAlias('org'),
          Flag.optional,
          Flag.withDescription(
            'Filter by organization ID. Defaults to the active organization.',
          ),
        ),
      product_id: Flag.String('product-id')
        .pipe(Flag.atLeast(1))
        .pipe(Flag.optional, Flag.withDescription('Filter by product ID.')),
      external_product_id: Flag.String('external-product-id')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription('Filter by product external ID.'),
        ),
      customer_id: Flag.String('customer-id')
        .pipe(Flag.atLeast(1))
        .pipe(Flag.optional, Flag.withDescription('Filter by customer ID.')),
      external_customer_id: Flag.String('external-customer-id')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription('Filter by customer external ID.'),
        ),
      status: Flag.Literals('status', [
        'open',
        'expired',
        'confirmed',
        'succeeded',
        'failed',
      ])
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription('Filter by checkout session status.'),
        ),
      query: nullableStringFlag('query').pipe(
        Flag.optional,
        Flag.withDescription('Filter by customer email.'),
      ),
      created_after: nullableStringFlag('created-after').pipe(
        Flag.optional,
        Flag.withDescription(
          'Only include checkout sessions created after this date.',
        ),
      ),
      created_before: nullableStringFlag('created-before').pipe(
        Flag.optional,
        Flag.withDescription(
          'Only include checkout sessions created before this date.',
        ),
      ),
      page: Flag.Int('page').pipe(
        Flag.optional,
        Flag.withDescription('Page number, defaults to 1.'),
      ),
      limit: Flag.Int('limit').pipe(
        Flag.optional,
        Flag.withDescription('Size of a page, defaults to 10. Maximum is 100.'),
      ),
      sorting: Flag.Literals('sorting', [
        'created_at',
        '-created_at',
        'expires_at',
        '-expires_at',
        'status',
        '-status',
      ])
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription(
            'Sorting criterion. Several criteria can be used simultaneously and will be applied in order. Add a minus sign `-` before the criteria name to sort by descending order.',
          ),
        ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const query = mergeInput<Query>(config.data, {
        organization_id: config.input.organization_id,
        product_id: config.input.product_id,
        external_product_id: config.input.external_product_id,
        customer_id: config.input.customer_id,
        external_customer_id: config.input.external_customer_id,
        status: config.input.status,
        query: config.input.query,
        created_after: config.input.created_after,
        created_before: config.input.created_before,
        page: config.input.page,
        limit: config.input.limit,
        sorting: config.input.sorting,
      })
      yield* api.execute({
        operationId: 'checkouts:list',
        apiVersion: '2027-01',
        method: 'GET',
        requiresConfirmation: false,
        confirm: false,
        organizationId: query.organization_id,
        fields: config.fields,
        invoke: (client) => client.checkouts.list(query),
      })
    }),
).pipe(
  Command.withDescription('List checkout sessions. (preview, API 2027-01)'),
)
