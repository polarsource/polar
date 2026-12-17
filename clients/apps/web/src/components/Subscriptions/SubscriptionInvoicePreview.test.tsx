import { useSubscriptionOrderPreview } from '@/hooks/queries/subscriptions'
import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { schemas } from '@polar-sh/client'
import { render } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import SubscriptionInvoicePreview, {
  useSubscriptionUpcomingCharge,
} from './SubscriptionInvoicePreview'

vi.mock('@/hooks/queries', () => ({
  useProduct: () => ({
    data: {
      name: 'Starter',
      prices: [
        {
          amount_type: 'fixed',
          price_currency: 'usd',
          price_amount: 1000,
        },
      ],
    },
  }),
}))

vi.mock('@/hooks/queries/subscriptions', () => ({
  useSubscriptionOrderPreview: vi.fn(),
}))

vi.mock('@/components/Orders/InvoicePreview', () => ({
  InvoicePreview: ({
    items,
    appliedBalanceAmount,
    dueAmount,
  }: {
    items: { id: string; label: string; amount: number }[]
    appliedBalanceAmount?: number | null
    dueAmount?: number | null
  }) => (
    <div>
      {items.map((item) => (
        <span key={item.id}>
          {item.label} {item.amount};
        </span>
      ))}
      <span>Applied balance {appliedBalanceAmount}</span>
      <span>To be paid {dueAmount}</span>
    </div>
  ),
}))

const subscription = {
  id: 'subscription-1',
  status: 'active',
  cancel_at_period_end: false,
  ended_at: null,
  pause_at_period_end: false,
  resumes_at: null,
  pending_update: null,
  product_id: 'product-1',
  seats: null,
  prices: [{ amount_type: 'fixed', price_amount: 1000, price_currency: 'usd' }],
  meters: [],
  currency: 'usd',
  product: { name: 'Starter' },
  current_period_end: '2026-10-27T00:00:00Z',
} as unknown as schemas['Subscription']

const mockRenewal = (
  renewal: schemas['OrderPreview'] | null = createOrderPreview({
    items: [createOrderPreviewItem({ amount: 1000 })],
    applied_balance_amount: -500,
    due_amount: 500,
  }),
) =>
  vi.mocked(useSubscriptionOrderPreview).mockReturnValue({
    data: createOrderPreviewResponse({
      upcoming_orders: renewal ? [renewal] : [],
    }),
    isLoading: false,
  } as unknown as ReturnType<typeof useSubscriptionOrderPreview>)

const UpcomingCharge = ({
  subscription,
}: {
  subscription: schemas['Subscription']
}) => {
  const charge = useSubscriptionUpcomingCharge(subscription)
  return charge ? (
    <>
      {charge.title}
      <SubscriptionInvoicePreview subscription={subscription} charge={charge} />
    </>
  ) : null
}

describe('SubscriptionInvoicePreview', () => {
  beforeEach(() => {
    mockRenewal()
  })

  it('passes the customer credit through to the invoice preview', () => {
    const { container } = render(<UpcomingCharge subscription={subscription} />)

    expect(container.textContent).toContain('Upcoming renewal')
    expect(container.textContent).toContain('Applied balance -500')
    expect(container.textContent).toContain('To be paid 500')
  })

  it('hides the final charge when usage is billed on its own meter cycle', () => {
    const { container } = render(
      <UpcomingCharge
        subscription={
          {
            ...subscription,
            cancel_at_period_end: true,
            current_meter_period_end: '2026-10-01T00:00:00Z',
            meters: [
              {
                id: 'meter-1',
                amount: 1840,
                meter: { id: 'meter', name: 'API requests' },
              },
            ],
          } as unknown as schemas['Subscription']
        }
      />,
    )

    expect(container.textContent).toBe('')
  })

  it('keeps the renewal of a free plan with a scheduled paid plan', () => {
    const { container } = render(
      <UpcomingCharge
        subscription={
          {
            ...subscription,
            prices: [
              { amount_type: 'fixed', price_amount: 0, price_currency: 'usd' },
            ],
            current_meter_period_end: '2026-10-01T00:00:00Z',
            meters: [
              {
                id: 'meter-1',
                amount: 1840,
                meter: { id: 'meter', name: 'API requests' },
              },
            ],
          } as unknown as schemas['Subscription']
        }
      />,
    )

    expect(container.textContent).toContain('Upcoming renewal')
  })

  it('shows the recurring items as one base row next to the prorations', () => {
    mockRenewal(
      createOrderPreview({
        items: [
          createOrderPreviewItem({
            product_price_id: 'price-fixed',
            amount: 1000,
          }),
          createOrderPreviewItem({ amount: 500 }),
          createOrderPreviewItem({
            product_price_id: 'price-metered',
            amount: 999,
          }),
          createOrderPreviewItem({
            proration: true,
            label: 'Seats increase',
            amount: 250,
          }),
        ],
      }),
    )

    const { container } = render(
      <UpcomingCharge
        subscription={
          {
            ...subscription,
            prices: [
              {
                id: 'price-fixed',
                amount_type: 'fixed',
                price_amount: 1000,
                price_currency: 'usd',
              },
              {
                id: 'price-metered',
                amount_type: 'metered_unit',
                price_currency: 'usd',
              },
            ],
          } as unknown as schemas['Subscription']
        }
      />,
    )

    expect(container.textContent).toContain('Starter 1500;')
    expect(container.textContent).not.toContain('999')
    expect(container.textContent).toContain('Seats increase 250;')
  })

  it('renders nothing when no renewal is scheduled', () => {
    mockRenewal(null)

    const { container } = render(<UpcomingCharge subscription={subscription} />)

    expect(container.textContent).toBe('')
  })
})
