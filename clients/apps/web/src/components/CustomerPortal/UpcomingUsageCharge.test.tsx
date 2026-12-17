import { useCustomerOrderPreview } from '@/hooks/queries/customerPortal'
import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { Client, schemas } from '@polar-sh/client'
import { render } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { UpcomingUsageCharge } from './UpcomingUsageCharge'

vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerOrderPreview: vi.fn(() => ({ data: undefined })),
}))

const subscription = (amount: number) =>
  ({
    id: 'subscription-1',
    status: 'active',
    currency: 'usd',
    current_period_end: '2027-01-01T00:00:00Z',
    current_meter_period_end: '2026-11-01T00:00:00Z',
    meters: [
      { id: 'meter-1', amount, meter: { id: 'meter', name: 'API requests' } },
    ],
  }) as unknown as schemas['CustomerSubscription']

describe('UpcomingUsageCharge', () => {
  it('shows the usage charge with its discount', () => {
    vi.mocked(useCustomerOrderPreview).mockReturnValue({
      data: createOrderPreviewResponse({
        upcoming_orders: [
          createOrderPreview({
            billing_reason: 'subscription_meter_cycle',
            items: [createOrderPreviewItem({ type: 'metered', amount: 1840 })],
            discount_amount: 460,
            net_amount: 1380,
            total_amount: 1380,
          }),
          createOrderPreview({
            items: [createOrderPreviewItem({ amount: 9900 })],
          }),
        ],
      }),
      isSuccess: true,
    } as unknown as ReturnType<typeof useCustomerOrderPreview>)

    const { container } = render(
      <UpcomingUsageCharge
        subscription={subscription(1840)}
        api={{} as Client}
      />,
    )

    const text = container.textContent ?? ''
    expect(text).toContain('Upcoming usage charge')
    expect(text).toContain('API requests')
    expect(text).toMatch(/Discount\s*-\$4\.60/)
    expect(text).toMatch(/Estimated total\s*\$13\.80/)
  })

  it('renders nothing without overage', () => {
    const { container } = render(
      <UpcomingUsageCharge subscription={subscription(0)} api={{} as Client} />,
    )

    expect(container.textContent).toBe('')
    expect(useCustomerOrderPreview).toHaveBeenLastCalledWith(
      {},
      'subscription-1',
      null,
      false,
    )
  })
})
