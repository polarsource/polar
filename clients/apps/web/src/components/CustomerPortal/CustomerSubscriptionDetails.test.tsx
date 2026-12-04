import { Client, schemas } from '@polar-sh/client'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import CustomerSubscriptionDetails from './CustomerSubscriptionDetails'

vi.mock('@/app/actions', () => ({ default: vi.fn() }))
vi.mock('@/components/Toast/use-toast', () => ({ toast: vi.fn() }))
vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerCancelSubscription: () => ({ isPending: false, isSuccess: false }),
  useCustomerClearPendingSubscriptionUpdate: () => ({ isPending: false }),
  usePortalAuthenticatedUser: () => ({ data: undefined }),
}))
vi.mock('@/utils/customerPortal', () => ({ hasBillingPermission: () => true }))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))
vi.mock('./CurrentPeriodOverview', () => ({
  CurrentPeriodOverview: () => null,
}))
vi.mock('./UpcomingUsageCharge', () => ({ UpcomingUsageCharge: () => null }))
vi.mock('./SubscriptionDateRows', () => ({
  SubscriptionDateRows: () => null,
  PendingUpdateRows: () => null,
}))
vi.mock('./CustomerSubscriptionHeader', () => ({
  CustomerSubscriptionHeader: () => null,
}))
vi.mock('./CustomerChangePlanModal', () => ({ default: () => null }))
vi.mock('./CustomerPortalSubscription', () => ({ default: () => null }))
vi.mock('./TrialSubscriptionActions', () => ({
  TrialBillingDetailsAlert: () => null,
  TrialEndedAlert: () => null,
  TrialEndedSubscriptionActions: () => null,
  TrialSubscriptionActions: () => <button>Cancel trial</button>,
}))

const buildSubscription = (status: string) =>
  ({
    id: 'subscription-1',
    status,
    ended_at: null,
    ends_at: null,
    cancel_at_period_end: false,
    current_period_end: null,
    pause_at_period_end: false,
    resumes_at: null,
    pending_update: null,
    meters: [],
    product: {
      organization: {
        slug: 'acme',
        customer_portal_settings: { subscription: { update_plan: true } },
      },
    },
  }) as unknown as schemas['CustomerSubscription']

const renderDetails = (status: string) =>
  render(
    <CustomerSubscriptionDetails
      subscription={buildSubscription(status)}
      products={[]}
      api={{} as Client}
      onUserSubscriptionUpdate={vi.fn()}
      customerSessionToken="token"
    />,
  )

describe('CustomerSubscriptionDetails', () => {
  it.each(['trialing', 'active'])(
    'offers Manage subscription on a %s subscription',
    (status) => {
      renderDetails(status)

      expect(
        screen.getAllByRole('button', { name: 'Manage subscription' }).length,
      ).toBeGreaterThan(0)
    },
  )

  it('keeps the trial actions next to Manage subscription', () => {
    renderDetails('trialing')

    expect(
      screen.getByRole('button', { name: 'Cancel trial' }),
    ).toBeInTheDocument()
  })
})
