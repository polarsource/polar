'use client'

import MetricChart from '@/components/Metrics/MetricChart'
import { useMeterQuantities } from '@/hooks/queries/meters'
import { ParsedMetricPeriod } from '@/hooks/queries/metrics'
import { schemas } from '@polar-sh/client'
import { SegmentedControl, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { subDays, subHours, subMonths } from 'date-fns'
import { parseAsStringLiteral, useQueryState } from 'nuqs'
import { type ReactNode, useState } from 'react'
import { Delta } from './MeterDelta'
import { formatQuantity, getUnitLabel } from './meterDefinition'

const formatAxisQuantity = (value: number) =>
  formatQuantity(value, { compact: true })

const RANGES = {
  '24h': {
    interval: 'hour',
    since: (d: Date) => subHours(d, 24),
    previous: 'previous 24 hours',
  },
  '7d': {
    interval: 'day',
    since: (d: Date) => subDays(d, 7),
    previous: 'previous 7 days',
  },
  '30d': {
    interval: 'day',
    since: (d: Date) => subDays(d, 30),
    previous: 'previous 30 days',
  },
  '90d': {
    interval: 'week',
    since: (d: Date) => subDays(d, 90),
    previous: 'previous 90 days',
  },
  '12m': {
    interval: 'month',
    since: (d: Date) => subMonths(d, 12),
    previous: 'previous 12 months',
  },
} as const satisfies Record<
  string,
  {
    interval: schemas['TimeInterval']
    since: (date: Date) => Date
    previous: string
  }
>

type FixedRange = keyof typeof RANGES
type Range = FixedRange | 'period'
const FIXED_RANGES = Object.keys(RANGES) as FixedRange[]
const ALL_RANGES: Range[] = ['period', ...FIXED_RANGES]

// Sums and counts add up across periods, so they read best as bars.
const ADDITIVE: schemas['Meter']['aggregation']['func'][] = ['count', 'sum']

export const MeterUsageChart = ({
  meter,
  customerId,
  period,
  periodSummary,
}: {
  meter: schemas['Meter']
  // Narrows the usage down to one customer.
  customerId?: string
  // A billing period to offer as a range of its own, and start on.
  period?: { start: Date; end: Date } | null
  // Shown under the headline for the billing period, in place of a comparison.
  periodSummary?: ReactNode
}) => {
  const [rangeParam, setRange] = useQueryState(
    'range',
    parseAsStringLiteral(ALL_RANGES),
  )
  const range: Range =
    rangeParam === 'period' && !period
      ? '30d'
      : (rangeParam ?? (period ? 'period' : '30d'))
  const [now] = useState(() => new Date())

  const { start, end, interval } =
    range === 'period' && period
      ? { start: period.start, end: period.end, interval: 'day' as const }
      : {
          start: RANGES[range as FixedRange].since(now),
          end: now,
          interval: RANGES[range as FixedRange].interval,
        }
  const previousStart = new Date(
    start.getTime() - (end.getTime() - start.getTime()),
  )
  const previousLabel =
    range === 'period'
      ? 'previous period'
      : RANGES[range as FixedRange].previous

  // Customers' usage is summed, as it would be billed.
  const common = {
    interval,
    customer_aggregation_function: 'sum',
    ...(customerId ? { customer_id: customerId } : {}),
  } as const
  const { data: current, isLoading } = useMeterQuantities(meter.id, {
    ...common,
    start_timestamp: start.toISOString(),
    end_timestamp: end.toISOString(),
  })
  const { data: previous } = useMeterQuantities(meter.id, {
    ...common,
    start_timestamp: previousStart.toISOString(),
    end_timestamp: start.toISOString(),
  })

  return (
    <Box flexDirection="column" rowGap="xl">
      <Box justifyContent="between" alignItems="start" gap="l" flexWrap="wrap">
        <Box flexDirection="column" rowGap="xs" minWidth={0}>
          <Text color="text-secondary">Usage</Text>
          <Box alignItems="baseline" gap="s">
            <Heading as="p" size="xs" fontVariantNumeric="tabular-nums">
              {current ? formatQuantity(current.total) : '—'}
            </Heading>
            <Text color="text-secondary">{getUnitLabel(meter)}</Text>
          </Box>
          {range === 'period' && periodSummary ? (
            periodSummary
          ) : current && previous ? (
            <Delta
              current={current.total}
              previous={previous.total}
              label={previousLabel}
            />
          ) : (
            <Box height={18} />
          )}
        </Box>
        <SegmentedControl<Range>
          options={[
            ...(period ? [{ value: 'period' as const, label: 'Period' }] : []),
            ...FIXED_RANGES.map((key) => ({ value: key, label: key })),
          ]}
          value={range}
          onChange={setRange}
        />
      </Box>
      {isLoading || !current ? (
        <div className="animate-pulse">
          <Box
            height={240}
            borderRadius="m"
            backgroundColor="background-card"
          />
        </div>
      ) : (
        <MetricChart
          data={current.quantities as unknown as ParsedMetricPeriod[]}
          previousData={
            previous?.quantities as unknown as ParsedMetricPeriod[] | undefined
          }
          interval={interval}
          height={240}
          showYAxis
          metric={{
            slug: 'quantity',
            display_name: meter.name,
            type: 'scalar',
          }}
          chartType={ADDITIVE.includes(meter.aggregation.func) ? 'bar' : 'line'}
          maxBarSize={4}
          yAxisFormatter={formatAxisQuantity}
        />
      )}
    </Box>
  )
}
