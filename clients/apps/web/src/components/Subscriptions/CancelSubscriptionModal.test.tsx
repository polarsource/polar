import { useSubscriptionOrderPreview } from '@/hooks/queries'
import { createOrderPreviewResponse } from '@/test-utils/orderPreview'
import { schemas } from '@polar-sh/client'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import CancelSubscriptionModal from './CancelSubscriptionModal'

vi.mock('@/hooks/queries', () => ({
  useSubscriptionOrderPreview: vi.fn(),
  useUpdateSubscription: () => ({ isPending: false, mutateAsync: vi.fn() }),
}))

vi.mock('react-hook-form', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-hook-form')>()
  return {
    ...actual,
    useWatch: () => 'revoke',
  }
})

const subscription = {
  id: 'subscription-1',
  status: 'past_due',
  currency: 'usd',
  current_period_end: '2026-12-01T00:00:00Z',
  product: { name: 'Pro' },
} as unknown as schemas['Subscription']

const mockPreview = (voidedDueAmounts: number[]) =>
  vi.mocked(useSubscriptionOrderPreview).mockReturnValue({
    data: createOrderPreviewResponse({
      voided_orders: voidedDueAmounts.map(
        (due_amount) => ({ due_amount }) as schemas['Order'],
      ),
    }),
  } as unknown as ReturnType<typeof useSubscriptionOrderPreview>)

describe('CancelSubscriptionModal', () => {
  it('warns that revoking drops the outstanding payments', () => {
    mockPreview([1500, 500])

    render(
      <CancelSubscriptionModal subscription={subscription} hide={vi.fn()} />,
    )

    expect(
      screen.getByText('This subscription has a failed payment'),
    ).toBeTruthy()
    expect(
      screen.getByText(/outstanding \$20(\.00)? won't be collected/),
    ).toBeTruthy()
    expect(useSubscriptionOrderPreview).toHaveBeenLastCalledWith(
      'subscription-1',
      { revoke: true },
      { enabled: true },
    )
  })

  it('does not warn when revoking keeps collecting', () => {
    mockPreview([])

    render(
      <CancelSubscriptionModal subscription={subscription} hide={vi.fn()} />,
    )

    expect(
      screen.queryByText('This subscription has a failed payment'),
    ).toBeNull()
  })
})
