import { renderWithProviders } from '@/test-utils/render'
import { server } from '@/test-utils/server'
import { schemas } from '@polar-sh/client'
import { screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { NuqsTestingAdapter } from 'nuqs/adapters/testing'
import { describe, expect, it, vi } from 'vitest'
import { MeterUsageChart } from './MeterUsageChart'

vi.mock('@/hooks/queries/retry', () => ({ defaultRetry: false }))

const rejectQuantities = () => {
  const requested = vi.fn()
  server.use(
    http.get('http://api.polar.test/v1/meters/:id/quantities', () => {
      requested()
      return HttpResponse.json(
        { error: 'BadRequest', detail: 'Bad request' },
        { status: 400 },
      )
    }),
  )
  return requested
}

const renderChart = (aggregation: schemas['Meter']['aggregation']) =>
  renderWithProviders(
    <NuqsTestingAdapter>
      <MeterUsageChart
        meter={
          {
            id: 'meter_1',
            name: 'Seats',
            unit: 'scalar',
            aggregation,
          } as schemas['Meter']
        }
        period={{ start: new Date('2026-12-01'), end: new Date('2027-01-01') }}
        periodSummary="5 of 10 credits left"
      />
    </NuqsTestingAdapter>,
  )

describe('MeterUsageChart', () => {
  it('says last meters have no chart, without requesting quantities', () => {
    const requested = rejectQuantities()
    renderChart({ func: 'last', property: 'seats' })

    expect(screen.getByText('No usage chart')).toBeInTheDocument()
    expect(screen.getByText('5 of 10 credits left')).toBeInTheDocument()
    expect(requested).not.toHaveBeenCalled()
  })

  it('reports a failed request instead of loading forever', async () => {
    const requested = rejectQuantities()
    renderChart({ func: 'count' })

    await waitFor(() =>
      expect(screen.getByText('Usage failed to load')).toBeInTheDocument(),
    )
    expect(requested).toHaveBeenCalled()
  })
})
