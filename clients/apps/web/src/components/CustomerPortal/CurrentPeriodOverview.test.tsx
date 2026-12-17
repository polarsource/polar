import { useCustomerOrderPreview } from '@/hooks/queries/customerPortal'
import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { Client, schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { render } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CurrentPeriodOverview } from './CurrentPeriodOverview'

vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerOrderPreview: vi.fn(),
}))

const createSeatPrice = (amount: number): schemas['ProductPriceSeatBased'] =>
  ({
    amount_type: 'seat_based',
    price_currency: 'usd',
    tiers: {
      type: 'volume',
      tiers: [{ bound: null, unit_amount: String(amount) }],
    },
  }) as schemas['ProductPriceSeatBased']

const createFixedPrice = (amount: number): schemas['ProductPriceFixed'] =>
  ({
    amount_type: 'fixed',
    price_currency: 'usd',
    price_amount: amount,
  }) as schemas['ProductPriceFixed']

const createCustomPrice = (): schemas['ProductPriceCustom'] =>
  ({
    amount_type: 'custom',
    price_currency: 'usd',
    minimum_amount: 1000,
    maximum_amount: null,
    preset_amount: 2000,
  }) as schemas['ProductPriceCustom']

const createProduct = (
  id: string,
  price: schemas['ProductPrice'],
): schemas['CustomerProduct'] =>
  ({
    id,
    name: 'Team plan',
    recurring_interval: 'month',
    recurring_interval_count: 1,
    prices: [price],
  }) as schemas['CustomerProduct']

const createSubscription = (
  price: schemas['ProductPrice'],
  pendingProductId: string | null = null,
  amount = 5000,
): schemas['CustomerSubscription'] =>
  ({
    id: 'subscription-1',
    amount,
    currency: 'usd',
    recurring_interval: 'month',
    recurring_interval_count: 1,
    status: 'active',
    current_period_end: '2026-09-13T00:00:00Z',
    cancel_at_period_end: false,
    ended_at: null,
    pause_at_period_end: false,
    resumes_at: null,
    product_id: 'product-1',
    seats: 2,
    prices: [price],
    meters: [],
    pending_update: pendingProductId
      ? { product_id: pendingProductId, seats: null }
      : null,
  }) as unknown as schemas['CustomerSubscription']

const mockChargePreview = (
  baseAmount: number,
  appliedBalanceAmount = 0,
  extraItems: schemas['OrderPreviewItem'][] = [],
) => {
  const items = [
    createOrderPreviewItem({ type: 'recurring', amount: baseAmount }),
    ...extraItems,
  ]
  const total = items.reduce((sum, item) => sum + item.amount, 0)
  vi.mocked(useCustomerOrderPreview).mockReturnValue({
    data: createOrderPreviewResponse({
      upcoming_orders: [
        createOrderPreview({
          items,
          applied_balance_amount: appliedBalanceAmount,
          due_amount: total + appliedBalanceAmount,
        }),
      ],
    }),
    isSuccess: true,
  } as unknown as ReturnType<typeof useCustomerOrderPreview>)
}

describe('CurrentPeriodOverview', () => {
  beforeEach(() => {
    mockChargePreview(5000)
  })

  it('shows the locked amount instead of the current fixed catalog price', () => {
    mockChargePreview(2499)
    const subscription = createSubscription(createFixedPrice(2499), null, 2499)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createFixedPrice(1999))]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toContain(
      formatCurrency('compact')(2499, 'usd'),
    )
    expect(container.textContent).not.toContain(
      formatCurrency('compact')(1999, 'usd'),
    )
  })

  it('shows the locked amount instead of the custom catalog price label', () => {
    mockChargePreview(2499)
    const subscription = createSubscription(createCustomPrice(), null, 2499)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createCustomPrice())]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toContain(
      formatCurrency('compact')(2499, 'usd'),
    )
    expect(container.textContent).not.toContain('Pay what you want')
  })

  it('subtracts available customer credit from the amount due', () => {
    mockChargePreview(1000, -500)
    const subscription = createSubscription(createFixedPrice(1000), null, 1000)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createFixedPrice(1000))]}
        api={{} as Client}
      />,
    )

    const text = container.textContent ?? ''
    expect(text).toMatch(/Applied balance\s*-\$5/)
    expect(text).toMatch(/To be paid\s*\$5(?!\d)/)
  })

  it('hides the balance rows when no credit applies', () => {
    const subscription = createSubscription(createFixedPrice(5000), null, 5000)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createFixedPrice(5000))]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).not.toContain('Applied balance')
    expect(container.textContent).not.toContain('To be paid')
  })

  it('shows the locked total for the current seat-based product', () => {
    const lockedPrice = createSeatPrice(2500)
    const catalogPrice = createSeatPrice(2000)
    const subscription = createSubscription(lockedPrice)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', catalogPrice)]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toContain(
      formatCurrency('compact')(5000, 'usd'),
    )
    expect(container.textContent).not.toContain(
      formatCurrency('compact')(2000, 'usd'),
    )
  })

  it('shows the catalog per-seat price for a pending product change', () => {
    const lockedPrice = createSeatPrice(2500)
    const upcomingPrice = createSeatPrice(3000)
    const subscription = createSubscription(lockedPrice, 'product-2')
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-2', upcomingPrice)]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toContain(
      formatCurrency('compact')(3000, 'usd'),
    )
    expect(container.textContent).not.toContain(
      formatCurrency('compact')(2500, 'usd'),
    )
  })

  it('lists the pending prorations on the next charge', () => {
    mockChargePreview(5000, 0, [
      createOrderPreviewItem({
        type: 'proration',
        proration: true,
        label: 'Seats increase',
        amount: 1250,
      }),
    ])
    const subscription = createSubscription(createFixedPrice(5000), null, 5000)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createFixedPrice(5000))]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toContain('Seats increase')
    expect(container.textContent).toContain(
      formatCurrency('compact')(6250, 'usd'),
    )
  })

  it('renders nothing when no renewal is scheduled', () => {
    vi.mocked(useCustomerOrderPreview).mockReturnValue({
      data: createOrderPreviewResponse(),
      isSuccess: true,
    } as unknown as ReturnType<typeof useCustomerOrderPreview>)
    const subscription = createSubscription(createFixedPrice(5000), null, 5000)
    const { container } = render(
      <CurrentPeriodOverview
        subscription={subscription}
        products={[createProduct('product-1', createFixedPrice(5000))]}
        api={{} as Client}
      />,
    )

    expect(container.textContent).toBe('')
  })
})
