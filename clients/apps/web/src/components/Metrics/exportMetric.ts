import { type ParsedMetricsResponse } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { downloadFile } from './shareChartImage'

export const exportMetric = (
  data: ParsedMetricsResponse,
  metric: keyof schemas['Metrics'],
) => {
  const rows = [
    ['Timestamp', data.metrics[metric]?.display_name ?? metric],
    ...data.periods.map((period) => [
      period.timestamp.toISOString(),
      String(period[metric] ?? ''),
    ]),
  ]
  const csv = rows.map((row) => row.map((v) => `"${v}"`).join(',')).join('\n')
  downloadFile(new File([csv], `polar-${metric}.csv`, { type: 'text/csv' }))
}
