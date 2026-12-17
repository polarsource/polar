import { schemas } from '@polar-sh/client'
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { UpdateSubscriptionChangeSummary } from './UpdateSubscriptionChangeSummary'

vi.mock('@/hooks/queries', () => ({
  useDiscount: () => ({ data: undefined }),
}))

let preview: schemas['OrderPreviewResponse']

vi.mock('@/hooks/queries/subscriptions', () => ({
  useSubscriptionOrderPreview: () => ({ data: preview, isError: false }),
}))

const proration = (label: string, amount: number, tax_amount = 0) =>
  createOrderPreviewItem({
    proration: true,
    label,
    amount,
    tax_amount,
  })

const subscription = {
  id: 'subscription-1',
  status: 'active',
  currency: 'usd',
  discount_id: null,
  recurring_interval: 'month',
  recurring_interval_count: 1,
  current_period_end: '2026-12-01T00:00:00Z',
  trial_end: null,
  product: { name: 'Monthly', organization_id: 'org-1' },
} as unknown as schemas['Subscription']

const renderSummary = () =>
  render(
    <UpdateSubscriptionChangeSummary
      subscription={subscription}
      selectedProduct={{ name: 'Yearly' } as unknown as schemas['Product']}
      change={{ product_id: 'product-2', proration_behavior: 'prorate' }}
      isChangingDiscount={false}
      newDiscountId={null}
      trialOutcome={null}
    />,
  )

const renewal = createOrderPreview({
  items: [
    createOrderPreviewItem({ amount: 10000 }),
    proration('Remaining time on Yearly — Oct 1 – Dec 1', 9000, 900),
  ],
})

describe('UpdateSubscriptionChangeSummary', () => {
  beforeEach(() => {
    preview = createOrderPreviewResponse({
      proration_behavior: 'prorate',
      upcoming_orders: [renewal],
    })
  })

  it('defers a prorated change to the next invoice', () => {
    renderSummary()
    expect(screen.getByText(/added on the/)).toBeTruthy()
    expect(screen.getAllByText('$99.00')).toHaveLength(2)
    expect(screen.getByText('Remaining time on Yearly')).toBeTruthy()
  })

  it('shows no change summary for a discount-only edit', () => {
    render(
      <UpdateSubscriptionChangeSummary
        subscription={subscription}
        selectedProduct={undefined}
        change={null}
        isChangingDiscount
        newDiscountId={null}
        trialOutcome={null}
      />,
    )
    expect(screen.queryByText('Remaining time on Yearly')).toBeNull()
  })

  it('charges today when the server invoices the change immediately', () => {
    preview = createOrderPreviewResponse({
      proration_behavior: 'invoice',
      immediate_order: createOrderPreview({
        billing_reason: 'subscription_update',
        items: [proration('Yearly', 9000)],
        total_amount: 9000,
        due_amount: 9000,
      }),
      upcoming_orders: [renewal],
    })
    renderSummary()
    expect(screen.getByText('charged today')).toBeTruthy()
    expect(screen.queryByText(/on the .* invoice/)).toBeNull()
  })

  it('shows a credit the server invoices immediately', () => {
    preview = createOrderPreviewResponse({
      proration_behavior: 'invoice',
      immediate_order: createOrderPreview({
        billing_reason: 'subscription_update',
        items: [proration('Unused time on Monthly', -500)],
        total_amount: -500,
        due_amount: 0,
      }),
    })
    renderSummary()
    expect(screen.getByText('credit toward the next invoice')).toBeTruthy()
  })

  it('charges nothing today for a change at the next period', () => {
    preview = createOrderPreviewResponse({
      proration_behavior: 'next_period',
      upcoming_orders: [renewal],
    })
    renderSummary()
    expect(screen.getByText('$0.00')).toBeTruthy()
    expect(screen.getByText(/starts/)).toBeTruthy()
  })
})
