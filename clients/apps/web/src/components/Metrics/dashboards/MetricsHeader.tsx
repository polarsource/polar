'use client'

import DateRangePicker from '@/components/Metrics/DateRangePicker'
import IntervalPicker, {
  getNextValidInterval,
} from '@/components/Metrics/IntervalPicker'
import ProductSelect from '@/components/Products/ProductSelect'
import { schemas } from '@polar-sh/client'
import { useCallback, useMemo } from 'react'
import { useMetricsFilters } from './useMetricsFilters'

interface MetricsHeaderProps {
  organization: schemas['Organization']
  earliestDateISOString: string
}

export function MetricsHeader({
  organization,
  earliestDateISOString,
}: MetricsHeaderProps) {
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
  } = useMetricsFilters(earliestDateISOString)

  const dateRange = useMemo(
    () => ({ from: startDate, to: endDate }),
    [startDate, endDate],
  )

  const onIntervalChange = useCallback(
    (newInterval: schemas['TimeInterval']) => {
      setInterval(newInterval)
    },
    [setInterval],
  )

  const onDateChange = useCallback(
    (dateRange: { from: Date; to: Date }) => {
      const validInterval = getNextValidInterval(
        interval,
        dateRange.from,
        dateRange.to,
      )
      setStartDate(dateRange.from)
      setEndDate(dateRange.to)
      setInterval(validInterval)
    },
    [interval, setStartDate, setEndDate, setInterval],
  )

  const filterByExternalId =
    !!organization.feature_settings?.config_as_code_enabled && !productId

  const onProductSelect = (value: string[]) => {
    const selected = value.length > 0 ? value : null
    if (filterByExternalId) {
      setExternalProductId(selected)
    } else {
      setProductId(selected)
    }
  }

  return (
    // One row, in the page header beside the title or, on a phone, in a row
    // of its own that scrolls sideways.
    <div className="flex flex-row items-center gap-2">
      <div className="shrink-0">
        <IntervalPicker
          interval={interval}
          onChange={onIntervalChange}
          startDate={startDate}
          endDate={endDate}
        />
      </div>
      <div className="shrink-0">
        <DateRangePicker
          date={dateRange}
          onDateChange={onDateChange}
          minDate={minDate}
          className="w-full"
        />
      </div>
      <div className="shrink-0">
        <ProductSelect
          organization={organization}
          value={(filterByExternalId ? externalProductId : productId) ?? []}
          onChange={onProductSelect}
          includeArchived={true}
          className="w-auto"
          filterByExternalId={filterByExternalId}
        />
      </div>
    </div>
  )
}
