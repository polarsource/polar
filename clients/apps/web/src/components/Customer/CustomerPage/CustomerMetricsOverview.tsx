'use client'

import { formatDay } from '@/components/Events/timestampFormat'
import MetricChart from '@/components/Metrics/MetricChart'
import { ShareChartModal } from '@/components/Metrics/ShareChartModal'
import { useModal } from '@/components/Modal/useModal'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { type ParsedMetricsResponse, useMetrics } from '@/hooks/queries'
import {
  exportMetric,
  getFormattedMetricValue,
  getTimestampFormatter,
} from '@/utils/metrics'
import { schemas } from '@polar-sh/client'
import { Modal, Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, Download } from '@polar-sh/orbit/icons'
import { useState } from 'react'

const METRICS = [
  { key: 'revenue', label: 'Revenue' },
  { key: 'costs', label: 'Costs' },
  { key: 'cashflow', label: 'Profit' },
  { key: 'gross_margin_percentage', label: 'Profit margin' },
  { key: 'orders', label: 'Orders' },
] as const

type MetricKey = (typeof METRICS)[number]['key']

const CHART_HEIGHT = 200

const withRangeMargin = <T extends Partial<Record<MetricKey, number | null>>>(
  values: T,
) => ({
  ...values,
  gross_margin_percentage: values.revenue
    ? (values.cashflow ?? 0) / values.revenue
    : 0,
})

const withRangeProfit = (
  data: ParsedMetricsResponse,
): ParsedMetricsResponse => ({
  periods: data.periods.map(withRangeMargin),
  totals: withRangeMargin(data.totals),
  metrics: {
    ...data.metrics,
    ...Object.fromEntries(
      METRICS.map(({ key, label }) => [
        key,
        data.metrics[key] && { ...data.metrics[key], display_name: label },
      ]),
    ),
  },
})

interface CustomerMetricsOverviewProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
  dateRange: { startDate: Date; endDate: Date }
  interval: schemas['TimeInterval']
}

export const CustomerMetricsOverview = ({
  organization,
  customer,
  dateRange,
  interval,
}: CustomerMetricsOverviewProps) => {
  const { data: metricsData, isLoading } = useMetrics({
    ...dateRange,
    interval,
    organization_id: organization.id,
    customer_id: [customer.id],
    metrics: METRICS.map(({ key }) => key),
  })
  const [selected, setSelected] = useState<MetricKey>('revenue')
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null)

  const { isShown: isShareShown, show: showShare, hide: hideShare } = useModal()

  const data = metricsData && withRangeProfit(metricsData)
  const hovered =
    hoveredIndex === null ? undefined : data?.periods[hoveredIndex]
  const values = hovered ?? data?.totals
  const selectedMetric = data?.metrics[selected]
  const customerName = customer.name ?? customer.email ?? undefined

  const format = (key: MetricKey) => {
    const metric = data?.metrics[key]
    if (!metric || !values) return '—'
    if (key === 'gross_margin_percentage' && !values.revenue) return '—'
    return getFormattedMetricValue(metric, values[key] ?? 0)
  }

  return (
    <div className="@container">
      <div className="dark:border-polar-700 overflow-hidden rounded-xl border border-gray-200">
        <div
          role="group"
          aria-label="Metric shown in the chart"
          className="dark:bg-polar-800 grid grid-cols-2 bg-gray-50 @xl:grid-cols-3 @3xl:grid-cols-5"
        >
          {METRICS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === selected}
              onClick={() => setSelected(key)}
              className="dark:border-polar-700 dark:text-polar-500 dark:aria-pressed:bg-polar-900 dark:@3xl:aria-pressed:border-b-polar-900 -ml-px flex min-w-0 cursor-pointer flex-col gap-2 border-b border-l border-gray-200 px-6 py-5 text-left text-gray-500 outline-none last:col-span-2 hover:text-black focus-visible:ring-2 focus-visible:ring-gray-400 focus-visible:ring-inset aria-pressed:bg-white aria-pressed:text-black @3xl:last:col-span-1 @3xl:aria-pressed:border-b-white dark:hover:text-white dark:aria-pressed:text-white"
            >
              <Text as="span" color="inherit" truncate>
                {label}
              </Text>
              <Text
                as="span"
                variant="heading-xs"
                weight="book"
                color="inherit"
                tabularNums
              >
                {format(key)}
              </Text>
            </button>
          ))}
        </div>
        <Box flexDirection="column" padding="xl">
          <Box alignItems="center" justifyContent="between" minHeight={28}>
            <Text color="muted" tabularNums>
              {hovered
                ? getTimestampFormatter(interval)(hovered.timestamp)
                : `${formatDay(dateRange.startDate)} – ${formatDay(dateRange.endDate)}`}
            </Text>
            {data && (
              <ToolbarActionsMenu
                groups={[
                  [
                    {
                      key: 'share',
                      label: 'Share chart',
                      icon: <ArrowUpRight />,
                      onSelect: showShare,
                    },
                    {
                      key: 'export',
                      label: 'Export',
                      icon: <Download />,
                      onSelect: () => exportMetric(data, selected),
                    },
                  ],
                ]}
              />
            )}
          </Box>
          <Box display="block" height={CHART_HEIGHT} minWidth={0}>
            {data && selectedMetric ? (
              <MetricChart
                data={data.periods}
                interval={interval}
                metric={selectedMetric}
                height={CHART_HEIGHT}
                onDataIndexHover={setHoveredIndex}
              />
            ) : (
              <Box height="100%" alignItems="center" justifyContent="center">
                {isLoading ? (
                  <Spinner />
                ) : (
                  <Text color="muted">Could not load metrics</Text>
                )}
              </Box>
            )}
          </Box>
        </Box>
      </div>
      {data && (
        <Modal
          title={`Share ${customerName ? `${customerName} ` : ''}${selectedMetric?.display_name} Metric`}
          className="lg:w-fit!"
          isShown={isShareShown}
          hide={hideShare}
          modalContent={
            <ShareChartModal
              data={data}
              interval={interval}
              metric={selected}
              context={customerName}
            />
          }
        />
      )}
    </div>
  )
}
