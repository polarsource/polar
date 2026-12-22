import type { schemas } from '@polar-sh/client'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { NuqsTestingAdapter, type UrlUpdateEvent } from 'nuqs/adapters/testing'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/components/Metrics/IntervalPicker', () => ({
  default: () => null,
  getNextValidInterval: (interval: string) => interval,
}))
vi.mock('@/components/Metrics/DateRangePicker', () => ({
  default: () => null,
}))
vi.mock('@/components/Products/ProductSelect', () => ({
  default: ({
    value,
    onChange,
    filterByExternalId,
  }: {
    value: string[]
    onChange: (value: string[]) => void
    filterByExternalId: boolean
  }) => (
    <div>
      <span data-testid="mode">
        {filterByExternalId ? 'external' : 'internal'}
      </span>
      <span data-testid="value">{value.join(',')}</span>
      <button onClick={() => onChange(['selected'])}>select</button>
      <button onClick={() => onChange([])}>clear</button>
    </div>
  ),
}))

const { MetricsHeader } = await import('./MetricsHeader')

const organization = (configAsCode: boolean) =>
  ({
    id: 'org',
    feature_settings: { config_as_code_enabled: configAsCode },
  }) as unknown as schemas['Organization']

const renderHeader = (configAsCode: boolean, searchParams: string) => {
  const updates: UrlUpdateEvent[] = []
  render(
    <NuqsTestingAdapter
      searchParams={searchParams}
      onUrlUpdate={(event) => updates.push(event)}
    >
      <MetricsHeader
        organization={organization(configAsCode)}
        earliestDateISOString="2024-01-01"
      />
    </NuqsTestingAdapter>,
  )
  return () => updates.at(-1)?.searchParams
}

const click = async (name: string) => {
  await act(async () => {
    screen.getByRole('button', { name }).click()
  })
}

describe('MetricsHeader product selection', () => {
  afterEach(cleanup)

  it('clears external_product_id when selecting by product ID', async () => {
    const lastParams = renderHeader(false, '?external_product_id=stale')

    expect(screen.getByTestId('mode')).toHaveTextContent('internal')
    await click('select')

    await waitFor(() =>
      expect(lastParams()?.getAll('product_id')).toEqual(['selected']),
    )
    expect(lastParams()?.has('external_product_id')).toBe(false)
  })

  it('writes external_product_id when config-as-code is enabled', async () => {
    const lastParams = renderHeader(true, '?external_product_id=old')

    expect(screen.getByTestId('mode')).toHaveTextContent('external')
    await click('select')

    await waitFor(() =>
      expect(lastParams()?.getAll('external_product_id')).toEqual(['selected']),
    )
    expect(lastParams()?.has('product_id')).toBe(false)
  })

  it('removes both params when the selection is cleared', async () => {
    const lastParams = renderHeader(
      false,
      '?product_id=a&external_product_id=b',
    )

    await click('clear')

    await waitFor(() => expect(lastParams()?.toString()).toBe(''))
  })
})
