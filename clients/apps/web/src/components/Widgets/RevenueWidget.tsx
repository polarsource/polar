import { useMetrics } from '@/hooks/queries'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { endOfMonth, format, min, startOfMonth, subMonths } from 'date-fns'
import { toISODate } from '@/utils/metrics'
import { useState } from 'react'
import { MonthlyBars } from './MonthlyBars'
import { WidgetContainer } from './WidgetContainer'
import { WidgetError } from './WidgetError'
import { WidgetLink } from './WidgetLink'
import { WidgetGuard } from './WidgetGuard'

interface RevenueWidgetProps {
  className?: string
}

const WIDGET_TITLE = 'Revenue'
const MONTHS = 5

// Whole dollars, then compact from $10K so the month labels stay narrow.
const formatBarValue = (cents: number) => {
  const dollars = Math.round(cents / 100)
  return Math.abs(dollars) >= 10_000
    ? new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'usd',
        currencyDisplay: 'narrowSymbol',
        notation: 'compact',
        maximumFractionDigits: 1,
      }).format(dollars)
    : formatCurrency('statistics')(dollars * 100, 'usd')
}

const RevenueWidget = ({ className }: RevenueWidgetProps) => (
  <WidgetGuard
    permission="analytics:read"
    title={WIDGET_TITLE}
    className={className}
  >
    <RevenueWidgetContent className={className} />
  </WidgetGuard>
)

const RevenueWidgetContent = ({ className }: RevenueWidgetProps) => {
  const organization = useDashboardOrganization()
  const [today] = useState(() => new Date())

  const { data, isLoading, isError, refetch } = useMetrics({
    startDate: startOfMonth(subMonths(today, MONTHS - 1)),
    endDate: endOfMonth(today),
    organization_id: organization.id,
    interval: 'month',
    metrics: ['revenue'],
  })

  const periods = data?.periods ?? []
  const currentMonth = periods.at(-1)

  return (
    <WidgetContainer
      title={WIDGET_TITLE}
      headline={
        <Box alignItems="baseline" columnGap="m">
          <Text variant="heading-m" weight="book">
            {data && !isError
              ? formatCurrency('statistics')(currentMonth?.revenue ?? 0, 'usd')
              : '–'}
          </Text>
          {currentMonth && (
            <Text color="muted">{format(currentMonth.timestamp, 'MMMM')}</Text>
          )}
        </Box>
      }
      action={
        <WidgetLink
          href={`/dashboard/${organization.slug}/analytics/metrics`}
        />
      }
      className={className}
    >
      {isError ? (
        <WidgetError title="Couldn't load revenue" onRetry={() => refetch()} />
      ) : (
        <Box flexDirection="column" paddingBottom="m">
          <MonthlyBars
            loading={isLoading}
            bars={periods.map((period, index) => ({
              key: period.timestamp,
              label: format(period.timestamp, 'MMM'),
              value: period.revenue ?? 0,
              formatted: formatBarValue(period.revenue ?? 0),
              highlighted: index === periods.length - 1,
              href: `/dashboard/${organization.slug}/analytics/metrics?${new URLSearchParams(
                {
                  start_date: toISODate(startOfMonth(period.timestamp)),
                  end_date: toISODate(
                    min([endOfMonth(period.timestamp), today]),
                  ),
                  interval: 'day',
                },
              )}`,
            }))}
          />
        </Box>
      )}
    </WidgetContainer>
  )
}

export default RevenueWidget
