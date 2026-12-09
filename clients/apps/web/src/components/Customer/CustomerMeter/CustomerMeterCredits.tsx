'use client'

import { ReverseCreditButton } from '@/components/Customer/CreditHistory/ReverseCreditButton'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import {
  CondensedTable,
  type CondensedTableColumn,
  CondensedTableEmpty,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { useEvents } from '@/hooks/queries/events'
import { formatScalar } from '@/utils/formatters'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { History, Plus } from '@polar-sh/orbit/icons'
import { useState } from 'react'

// Mirroring the backend's limit on reversing a credit.
const REVERSIBLE_FOR_MS = 7 * 24 * 60 * 60 * 1000

type HistoryEvent = schemas['MeterCreditEvent'] | schemas['MeterResetEvent']

interface Row {
  event: HistoryEvent
  reversedUnits?: number
  reversible: boolean
}

const isCredit = (event: HistoryEvent): event is schemas['MeterCreditEvent'] =>
  event.name === 'meter.credited'

const describe = (event: HistoryEvent) => {
  if (!isCredit(event)) return 'Usage reset'
  if (event.metadata.reason === 'meter_version_change')
    return 'Moved from previous meter version'
  if (event.metadata.reason === 'overdraft') return 'Overdraft carried over'
  if (event.metadata.rollover && event.metadata.reason !== 'manual')
    return 'Rolled over'
  if (event.metadata.reason === 'manual') return 'Manual credit'
  return event.metadata.units < 0
    ? 'Benefit credits revoked'
    : 'Benefit credits'
}

const formatUnits = (units: number) =>
  `${units < 0 ? '−' : '+'}${formatScalar(Math.abs(units))}`

const columns: CondensedTableColumn<Row>[] = [
  {
    id: 'time',
    header: 'Time',
    meta: { width: 128, skeleton: [96] },
    cell: ({ row: { original } }) => (
      <EventTimestamp
        timestamp={original.event.timestamp}
        muted
        focusable={false}
      />
    ),
  },
  {
    id: 'change',
    header: 'Change',
    meta: { grow: 2, minWidth: 140, skeleton: [120, 160] },
    cell: ({ row: { original } }) => (
      <Box gap="s" alignItems="baseline" minWidth={0}>
        <Text lineClamp={1}>{describe(original.event)}</Text>
        {original.reversedUnits !== undefined && (
          <Text color="text-secondary" textWrap="nowrap">
            Reversed
          </Text>
        )}
      </Box>
    ),
  },
  {
    id: 'units',
    header: 'Units',
    meta: { width: 96, align: 'end', skeleton: [48] },
    cell: ({ row: { original } }) =>
      isCredit(original.event) ? (
        <Text
          fontVariantNumeric="tabular-nums"
          color={
            original.event.metadata.units < 0 ||
            original.reversedUnits !== undefined
              ? 'text-secondary'
              : 'text-primary'
          }
        >
          {formatUnits(original.event.metadata.units)}
        </Text>
      ) : (
        <Text color="text-secondary">—</Text>
      ),
  },
  {
    id: 'actions',
    header: '',
    meta: { width: 88, align: 'end' },
    cell: ({ row: { original } }) =>
      original.reversible && isCredit(original.event) ? (
        <ReverseCreditButton credit={original.event} />
      ) : null,
  },
]

// What changed the customer's balance on the meter: credits granted and
// reversed, and the resets that start each period.
export const CustomerMeterCredits = ({
  organization,
  customer,
  meter,
  periodStart,
  onAddCredits,
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
  meter: schemas['Meter']
  periodStart: Date | null
  onAddCredits?: () => void
}) => {
  const [reversibleSince] = useState(() => Date.now() - REVERSIBLE_FOR_MS)
  // Events can't be narrowed down to a meter by its ID in metadata here, so
  // the customer's credits and resets on every meter are fetched and sorted.
  const { data, isLoading } = useEvents(organization.id, {
    name: ['meter.credited', 'meter.reset'],
    customer_id: customer.id,
    limit: 100,
  })
  const events = (data?.items ?? []).filter(
    (event): event is HistoryEvent =>
      (event.name === 'meter.credited' || event.name === 'meter.reset') &&
      event.metadata.meter_id === meter.id,
  )
  const since = Math.max(reversibleSince, periodStart?.getTime() ?? 0)
  const credits = events.filter(isCredit)
  const reversals = new Map(
    credits.flatMap(({ parent_id, metadata }) =>
      parent_id ? [[parent_id, -metadata.units] as const] : [],
    ),
  )
  const ids = new Set(credits.map(({ id }) => id))
  const rows: Row[] = events
    // A reversal shows on the credit it undid.
    .filter(
      (event) =>
        !isCredit(event) || !event.parent_id || !ids.has(event.parent_id),
    )
    .map((event) => ({
      event,
      reversedUnits: reversals.get(event.id),
      reversible:
        isCredit(event) &&
        event.metadata.reason === 'manual' &&
        event.metadata.units > 0 &&
        !reversals.has(event.id) &&
        new Date(event.timestamp).getTime() >= since,
    }))
  const table = useCondensedTable({
    columns,
    rows,
    getRowId: (row) => row.event.id,
  })

  return (
    <Box flexDirection="column" rowGap="m">
      <Box alignItems="center" justifyContent="between" gap="m">
        <Text fontSize={3} textWrap="pretty" as="h2">
          Activity
        </Text>
        {onAddCredits && (
          <Button
            variant="ghost"
            wrapperClassNames="gap-1.5"
            onClick={onAddCredits}
          >
            <Plus className="size-4" />
            Add credits
          </Button>
        )}
      </Box>
      <Box flexDirection="column">
        {(isLoading || rows.length > 0) && (
          <CondensedTableHeader table={table} inset="m" />
        )}
        {isLoading ? (
          <CondensedTableSkeleton table={table} inset="m" />
        ) : rows.length === 0 ? (
          <CondensedTableEmpty
            icon={History}
            title="No activity yet"
            description="Credits and the resets that start each period show up here."
          />
        ) : (
          <CondensedTable table={table} inset="m" navigable={false} />
        )}
      </Box>
    </Box>
  )
}
