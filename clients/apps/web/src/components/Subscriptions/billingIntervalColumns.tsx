import FormattedUnits from '@/components/Meter/FormattedUnits'
import {
  OrderEntityLink,
  OrderStatusById,
} from '@/components/Orders/OrderEntityLink'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { BillingPeriodEntityLink } from './BillingPeriodEntityLink'
import { renderMeteredPrice } from '@/components/Products/ProductPriceLabel'
import {
  type CondensedTableColumn,
  type CondensedTableColumnMeta,
} from '@/components/Shared/CondensedTable'
import {
  StatusLabel,
  type StatusIconShape,
} from '@/components/Shared/StatusIcon'
import { isMeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

type Group = schemas['SubscriptionBillingIntervalUsageGroup']
type Generation = schemas['SubscriptionBillingIntervalGeneration']
type Status = schemas['BillingIntervalGenerationStatus'] | 'partial'

export type BillingIntervalRow = {
  id: string
  interval: schemas['SubscriptionBillingInterval']
  group: Group | null
}

export const getBillingIntervalRows = (
  usages: schemas['SubscriptionBillingIntervalUsage'][],
): BillingIntervalRow[] =>
  usages.flatMap(({ interval, groups }): BillingIntervalRow[] =>
    groups.length > 0
      ? groups.map((group, index) => ({
          id: `${interval.id}-${index}`,
          interval,
          group,
        }))
      : [{ id: interval.id, interval, group: null }],
  )

export const PERIOD_COLUMN: CondensedTableColumnMeta = { width: 200 }
export const PRICE_COLUMN: CondensedTableColumnMeta = { grow: 1, minWidth: 160 }
export const USAGE_COLUMN: CondensedTableColumnMeta = {
  width: 100,
  align: 'end',
}
export const AMOUNT_COLUMN: CondensedTableColumnMeta = {
  width: 100,
  align: 'end',
}
export const STATUS_COLUMN: CondensedTableColumnMeta = { width: 140 }
export const ORDER_COLUMN: CondensedTableColumnMeta = { width: 150 }

export const formatAmount = (amount: number, currency: string) =>
  formatCurrency('accounting')(amount, currency)

const STATUSES: Record<Status, { shape: StatusIconShape; label: string }> = {
  open: { shape: 'dashed', label: 'Open' },
  unbilled: { shape: 'half', label: 'Unbilled' },
  billed: { shape: 'check', label: 'Billed' },
  not_charged: { shape: 'minus', label: 'Not charged' },
  partial: { shape: 'most', label: 'Partly billed' },
}

// Where billing stands: the order's own status once usage is on one.
export const UsageStatus = ({
  status,
  orderId,
}: {
  status: Status
  orderId: string | null
}) => {
  const label = <StatusLabel {...STATUSES[status]} />
  return orderId ? (
    <OrderStatusById orderId={orderId} fallback={label} />
  ) : (
    label
  )
}

export const UsageOrder = ({
  organization,
  orderId,
}: {
  organization: schemas['Organization']
  orderId: string | null
}) =>
  orderId ? (
    <OrderEntityLink organization={organization} orderId={orderId} />
  ) : null

export const UsageUnits = ({
  units,
  credits = 0,
  late = 0,
}: {
  units: number
  credits?: number
  // Usage that arrived after the period's first billing, and was billed later.
  late?: number
}) => (
  <Box flexDirection="column" alignItems="end">
    <Text fontVariantNumeric="tabular-nums">
      <FormattedUnits value={units} />
    </Text>
    {credits > 0 && (
      <Text color="text-secondary" fontVariantNumeric="tabular-nums">
        −<FormattedUnits value={credits} /> credits
      </Text>
    )}
    {late > 0 && (
      <Text color="text-secondary" fontVariantNumeric="tabular-nums">
        <FormattedUnits value={late} /> arrived late
      </Text>
    )}
  </Box>
)

// What a billing run of a period was: its first, on time, or one for usage
// that arrived after that.
export const describeGeneration = (generation: number) =>
  generation <= 1
    ? 'On time'
    : generation === 2
      ? 'Arrived late'
      : `Arrived late, ${ordinal(generation - 1)} batch`

const ordinal = (n: number) => {
  const suffix =
    n % 100 >= 11 && n % 100 <= 13
      ? 'th'
      : (({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ??
        'th')
  return `${n}${suffix}`
}

const getGroupStatus = (
  generations: Generation[],
): { status: Status; orderId: string | null } => {
  const statuses = new Set(generations.map(({ status }) => status))
  const orderIds = new Set(generations.map(({ order_id }) => order_id))
  if (statuses.size === 1) {
    const [status] = statuses
    const [orderId] = orderIds
    return { status, orderId: orderIds.size === 1 ? orderId : null }
  }
  if (statuses.has('billed')) return { status: 'partial', orderId: null }
  return { status: statuses.has('open') ? 'open' : 'unbilled', orderId: null }
}

const POLICY_LABELS: Record<schemas['UsagePolicy'], string | null> = {
  charge: null,
  trial: 'Trial',
  paused: 'Paused',
}

export const getBillingIntervalColumns = (
  organization: schemas['Organization'],
  // Whose usage it is, so a period can lead to their events.
  customerId?: string,
): CondensedTableColumn<BillingIntervalRow>[] => [
  {
    id: 'period',
    header: 'Period',
    meta: PERIOD_COLUMN,
    cell: ({ row: { original } }) => {
      const { group, interval } = original
      const { period_start, period_end } = group ?? interval
      const { orderId } = group
        ? getGroupStatus(group.generations)
        : { orderId: null }
      return (
        <BillingPeriodEntityLink
          organization={organization}
          meter={interval.meter}
          start={period_start}
          end={period_end}
          customerId={customerId}
          orderId={orderId}
        />
      )
    },
  },
  {
    id: 'price',
    header: 'Price',
    meta: PRICE_COLUMN,
    cell: ({ row: { original } }) => {
      const { product, product_price, usage_policy } = original.interval
      return (
        <Box alignItems="center" columnGap="l" minWidth={0} flexWrap="wrap">
          <ProductEntityLink
            organization={organization}
            // Usage is only billed on subscriptions, so the product recurs.
            product={{ ...product, recurring_interval: 'recurring' }}
          />
          {isMeteredPrice(product_price) && (
            <Text color="text-secondary">
              {renderMeteredPrice(product_price)}
            </Text>
          )}
          {POLICY_LABELS[usage_policy] && (
            <Text color="text-secondary">{POLICY_LABELS[usage_policy]}</Text>
          )}
        </Box>
      )
    },
  },
  {
    id: 'status',
    header: 'Status',
    meta: STATUS_COLUMN,
    cell: ({ row: { original } }) =>
      original.group ? (
        <UsageStatus {...getGroupStatus(original.group.generations)} />
      ) : null,
  },
  {
    id: 'order',
    header: 'Order',
    meta: ORDER_COLUMN,
    cell: ({ row: { original } }) =>
      original.group ? (
        <UsageOrder
          organization={organization}
          orderId={getGroupStatus(original.group.generations).orderId}
        />
      ) : null,
  },
  {
    id: 'units',
    header: 'Usage',
    meta: USAGE_COLUMN,
    cell: ({ row: { original } }) =>
      original.group ? (
        <UsageUnits
          units={original.group.units}
          credits={original.group.credited_units}
          late={original.group.generations
            .filter(({ generation }) => generation > 1)
            .reduce((total, { units }) => total + units, 0)}
        />
      ) : (
        <Text color="text-secondary">No usage</Text>
      ),
  },
  {
    id: 'amount',
    header: 'Amount',
    meta: AMOUNT_COLUMN,
    cell: ({ row: { original } }) =>
      original.group ? (
        <Text fontVariantNumeric="tabular-nums">
          {formatAmount(
            original.group.amount,
            original.interval.product_price.price_currency,
          )}
        </Text>
      ) : null,
  },
]
