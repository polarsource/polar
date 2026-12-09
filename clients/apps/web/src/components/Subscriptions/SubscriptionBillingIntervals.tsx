'use client'

import {
  AGGREGATION_DISPLAY_NAMES,
  formatProperty,
} from '@/components/Meter/MeterFilterReadOnlyConfiguration'
import {
  CondensedTable,
  CondensedTableHeader,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { useSubscriptionBillingIntervals } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { BillingIntervalGenerationLine } from './BillingIntervalGenerationLine'
import {
  getBillingIntervalColumns,
  getBillingIntervalRows,
  type BillingIntervalRow,
} from './billingIntervalColumns'

const getRowId = (row: BillingIntervalRow) => row.id

// A meter's billing intervals for one subscription: each period's usage and
// what it was billed at, opening to the billing runs when there were several.
export const BillingIntervalsTable = ({
  organization,
  usages,
  customerId,
  bleed = true,
}: {
  organization: schemas['Organization']
  usages: schemas['SubscriptionBillingIntervalUsage'][]
  // Whose usage it is, so a period can lead to their events.
  customerId?: string
  // Pulls the table out to the edges, so its text lines up with the heading's.
  bleed?: boolean
}) => {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  const rows = getBillingIntervalRows(usages)
  const canExpand = (row: BillingIntervalRow) =>
    (row.group?.generations.length ?? 0) > 1
  // Only periods billed more than once open up, so the expander column is
  // left out when none were.
  const expandable = rows.some(canExpand)
  const table = useCondensedTable({
    columns: getBillingIntervalColumns(organization, customerId),
    rows,
    getRowId,
  })
  return (
    <Box flexDirection="column" marginHorizontal={bleed ? '-m' : undefined}>
      <CondensedTableHeader table={table} expandable={expandable} />
      <CondensedTable
        table={table}
        expansion={
          expandable
            ? {
                canExpand,
                isExpanded: (row) => !collapsed[row.id],
                onToggle: (row) =>
                  setCollapsed((current) => ({
                    ...current,
                    [row.id]: !current[row.id],
                  })),
                render: (row) =>
                  row.group?.generations.map((generation) => (
                    <BillingIntervalGenerationLine
                      key={`${generation.generation}-${generation.order_id}`}
                      organization={organization}
                      generation={generation}
                      currency={row.interval.product_price.price_currency}
                    />
                  )),
              }
            : undefined
        }
      />
    </Box>
  )
}

const MeterUsage = ({
  organization,
  usages,
  customerId,
}: {
  organization: schemas['Organization']
  usages: schemas['SubscriptionBillingIntervalUsage'][]
  customerId: string
}) => {
  const { meter } = usages[0].interval
  const aggregation = AGGREGATION_DISPLAY_NAMES[meter.aggregation.func]

  return (
    <Box flexDirection="column" rowGap="m">
      <Box alignItems="baseline" columnGap="m">
        <Heading level={4} size="xxs">
          {meter.name}
        </Heading>
        <Text color="text-secondary">
          {'property' in meter.aggregation
            ? `${aggregation} of ${formatProperty(meter.aggregation.property)}`
            : aggregation}
        </Text>
      </Box>
      <BillingIntervalsTable
        organization={organization}
        usages={usages}
        customerId={customerId}
      />
    </Box>
  )
}

export const SubscriptionBillingIntervals = ({
  organization,
  subscription,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
}) => {
  const enabled = !!organization.feature_settings?.reducer_billing_enabled
  const { data } = useSubscriptionBillingIntervals(subscription.id, { enabled })
  if (!data?.length) {
    return null
  }
  const byMeter = new Map<string, typeof data>()
  for (const usage of data) {
    const meterId = usage.interval.meter.id
    byMeter.set(meterId, [...(byMeter.get(meterId) ?? []), usage])
  }

  return (
    <Box
      as="section"
      aria-label="Meter usage"
      flexDirection="column"
      rowGap="2xl"
    >
      <Heading level={3} size="xs">
        Meter Usage
      </Heading>
      {[...byMeter.entries()].map(([meterId, usages]) => (
        <MeterUsage
          key={meterId}
          organization={organization}
          usages={usages}
          customerId={subscription.customer.id}
        />
      ))}
    </Box>
  )
}
