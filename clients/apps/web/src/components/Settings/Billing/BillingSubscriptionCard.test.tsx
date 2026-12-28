import type { schemas } from '@polar-sh/client'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { BillingSubscriptionCard } from './BillingSubscriptionCard'

it('offers Uncancel until the subscription is set to renew again', () => {
  const subscription = {
    status: 'active',
    plan: { name: 'Pro' },
    amount: 1000,
    currency: 'usd',
    cancel_at_period_end: true,
    current_period_end: '2099-01-01T00:00:00Z',
  } as schemas['OrganizationSubscription']
  const props = {
    plans: [],
    canUncancel: true,
    uncancelling: false,
    onChangePlan: vi.fn(),
    onUncancel: vi.fn(),
  }
  const { rerender } = render(
    <BillingSubscriptionCard {...props} subscription={subscription} />,
  )

  fireEvent.click(screen.getByRole('button', { name: 'Uncancel' }))
  expect(props.onUncancel).toHaveBeenCalledOnce()

  rerender(
    <BillingSubscriptionCard
      {...props}
      subscription={{ ...subscription, cancel_at_period_end: false }}
    />,
  )
  expect(screen.queryByRole('button', { name: 'Uncancel' })).toBeNull()
  expect(screen.getByText('Renews on')).toBeTruthy()
})
