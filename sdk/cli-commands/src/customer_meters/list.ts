// Generated from customer_meters:list (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Command, Flag } from 'effect/cli'
import { ApiRuntime } from '../runtime'
import { fields, data, mergeInput } from '../inputs'

type Query = NonNullable<Parameters<Polar['customerMeters']['list']>[0]>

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
      customer_id: Flag.String('customer-id')
        .pipe(Flag.atLeast(1))
        .pipe(Flag.optional, Flag.withDescription('Filter by customer ID.')),
      external_customer_id: Flag.String('external-customer-id')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription('Filter by external customer ID.'),
        ),
      meter_id: Flag.String('meter-id')
        .pipe(Flag.atLeast(1))
        .pipe(Flag.optional, Flag.withDescription('Filter by meter ID.')),
      external_meter_id: Flag.String('external-meter-id')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription('Filter by meter external ID.'),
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
        'modified_at',
        '-modified_at',
        'customer_id',
        '-customer_id',
        'customer_name',
        '-customer_name',
        'meter_id',
        '-meter_id',
        'meter_name',
        '-meter_name',
        'consumed_units',
        '-consumed_units',
        'credited_units',
        '-credited_units',
        'balance',
        '-balance',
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
        customer_id: config.input.customer_id,
        external_customer_id: config.input.external_customer_id,
        meter_id: config.input.meter_id,
        external_meter_id: config.input.external_meter_id,
        page: config.input.page,
        limit: config.input.limit,
        sorting: config.input.sorting,
      })
      yield* api.execute({
        operationId: 'customer_meters:list',
        apiVersion: '2027-01',
        method: 'GET',
        requiresConfirmation: false,
        confirm: false,
        organizationId: query.organization_id,
        fields: config.fields,
        invoke: (client) => client.customerMeters.list(query),
      })
    }),
).pipe(Command.withDescription('List customer meters. (preview, API 2027-01)'))
