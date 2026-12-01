'use client'

import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { getNextValidInterval } from '@/components/Metrics/IntervalPicker'
import { type Filter } from '@/components/Shared/FilterPopover'
import { useDateRangeFilter } from '@/components/Shared/Toolbar/useDateRangeFilter'
import { useProductFilter } from '@/components/Shared/Toolbar/useProductFilter'
import { schemas } from '@polar-sh/client'
import { Rows3 } from '@polar-sh/orbit/icons'
import { type ReactNode } from 'react'
import { useDashboardViewActions } from './DashboardViewHeader'
import { useMetricsFilters } from './useMetricsFilters'

const INTERVAL_LABELS: Record<schemas['TimeInterval'], string> = {
  hour: 'Hourly',
  day: 'Daily',
  week: 'Weekly',
  month: 'Monthly',
  year: 'Yearly',
}

// The metrics page, with what it shows set from its header: the interval,
// the dates and the products, in the toolbar's filter menu.
export function MetricsPageBody({
  organization,
  earliestDateISOString,
  children,
}: {
  organization: schemas['Organization']
  earliestDateISOString: string
  children: ReactNode
}) {
  const {
    interval,
    setInterval,
    startDate,
    setStartDate,
    endDate,
    setEndDate,
    productId,
    setProductId,
    externalProductId,
    setExternalProductId,
    minDate,
    defaultStartDate,
    defaultEndDate,
  } = useMetricsFilters(earliestDateISOString)
  const { action, menu } = useDashboardViewActions(
    organization,
    earliestDateISOString,
  )

  const setRange = (from: Date, to: Date) => {
    setStartDate(from)
    setEndDate(to)
    setInterval(getNextValidInterval(interval, from, to))
  }

  const dateFilter = useDateRangeFilter(
    organization,
    { from: startDate, to: endDate },
    (range) =>
      range ? setRange(range.from, range.to) : setRange(minDate, new Date()),
    {
      defaultRange: {
        range: { from: defaultStartDate, to: defaultEndDate },
        label: 'Last 30 days',
      },
    },
  )
  const productFilter = useProductFilter(
    organization,
    { product_id: productId, external_product_id: externalProductId },
    ({ product_id, external_product_id }) => {
      setProductId(product_id)
      setExternalProductId(external_product_id)
    },
  )
  const filters: Filter[] = [
    {
      key: 'interval',
      label: 'Interval',
      icon: <Rows3 className="size-4" />,
      type: 'single',
      // Only the intervals that suit the range on show.
      options: (Object.keys(INTERVAL_LABELS) as schemas['TimeInterval'][])
        .filter(
          (value) => getNextValidInterval(value, startDate, endDate) === value,
        )
        .map((value) => ({ value, label: INTERVAL_LABELS[value] })),
      value: interval,
      defaultValue: 'day',
      onChange: (value) =>
        setInterval((value as schemas['TimeInterval'] | null) ?? 'day'),
    },
    dateFilter,
    productFilter,
  ]
  const hasActiveFilters =
    interval !== 'day' ||
    (dateFilter.type === 'single' &&
      dateFilter.value !== dateFilter.defaultValue) ||
    !!productId?.length ||
    !!externalProductId?.length

  return (
    <DashboardBody
      title="Metrics"
      filters={filters}
      onResetFilters={
        hasActiveFilters
          ? () => {
              setInterval(null)
              setStartDate(null)
              setEndDate(null)
              setProductId(null)
              setExternalProductId(null)
            }
          : undefined
      }
      header={action}
      menu={menu}
    >
      {children}
    </DashboardBody>
  )
}
