import type { schemas } from '@polar-sh/client'
import { act, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import WithdrawModal from './WithdrawModal'

const { LATEST_PAYOUT_AT, payouts, estimate, supportEmail } = vi.hoisted(() => {
  const LATEST_PAYOUT_AT = new Date('2026-12-01T12:00:00Z')
  return {
    LATEST_PAYOUT_AT,
    payouts: { items: [{ created_at: LATEST_PAYOUT_AT.toISOString() }] },
    estimate: { gross_amount: 10000, fees_amount: 100, net_amount: 9900 },
    supportEmail: { email: 'support@example.com', verified: true },
  }
})
const PAYOUT_INTERVAL_SECONDS = 60 * 60

vi.mock('@/hooks/permissions', () => ({
  useHasPermission: () => true,
}))

vi.mock('@/hooks/queries', () => ({
  useOrganizationEmail: () => ({ data: supportEmail }),
}))

vi.mock('@/hooks/queries/payouts', () => ({
  usePayouts: () => ({
    data: payouts,
    isPending: false,
    isFetching: false,
  }),
  usePayoutEstimate: () => ({
    data: estimate,
    error: null,
    isFetching: false,
  }),
}))

vi.mock('@polar-sh/orbit', () => ({
  Button: ({ children }: { children: ReactNode }) => (
    <button type="button">{children}</button>
  ),
  Modal: ({
    isShown,
    modalContent,
  }: {
    isShown: boolean
    modalContent: ReactNode
  }) => (isShown ? <div>{modalContent}</div> : null),
  Spinner: () => null,
}))

const organization = {
  id: 'org_1',
  capabilities: { payouts: true },
} as schemas['Organization']

const account = {
  id: 'account_1',
  payout_interval: PAYOUT_INTERVAL_SECONDS,
} as schemas['Account']

const renderModal = (isShown: boolean) => (
  <WithdrawModal
    organization={organization}
    account={account}
    isShown={isShown}
    hide={() => {}}
  />
)

const COOLDOWN_TEXT = /You've recently requested a payout/
const WITHDRAW_TEXT = 'Withdraw your balance'

describe('WithdrawModal', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] })
    vi.setSystemTime(new Date(LATEST_PAYOUT_AT.getTime() + 30 * 60 * 1000))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('lifts the cooldown while the modal is open', () => {
    render(renderModal(true))
    expect(screen.getByText(COOLDOWN_TEXT)).toBeTruthy()
    expect(screen.queryByText(WITHDRAW_TEXT)).toBeNull()

    act(() => {
      vi.advanceTimersByTime(30 * 60 * 1000)
    })

    expect(screen.queryByText(COOLDOWN_TEXT)).toBeNull()
    expect(screen.getByText(WITHDRAW_TEXT)).toBeTruthy()
  })

  it('lifts the cooldown for a modal opened after it expires', () => {
    const { rerender } = render(renderModal(false))

    act(() => {
      vi.advanceTimersByTime(30 * 60 * 1000)
    })
    rerender(renderModal(true))

    expect(screen.queryByText(COOLDOWN_TEXT)).toBeNull()
    expect(screen.getByText(WITHDRAW_TEXT)).toBeTruthy()
  })

  it('stays blocked until the cooldown ends when it exceeds the timer limit', () => {
    vi.setSystemTime(LATEST_PAYOUT_AT)
    const longAccount = {
      ...account,
      payout_interval: 30 * 24 * 60 * 60,
    } as schemas['Account']
    render(
      <WithdrawModal
        organization={organization}
        account={longAccount}
        isShown
        hide={() => {}}
      />,
    )

    act(() => {
      vi.advanceTimersByTime(29 * 24 * 60 * 60 * 1000)
    })
    expect(screen.getByText(COOLDOWN_TEXT)).toBeTruthy()

    act(() => {
      vi.advanceTimersByTime(24 * 60 * 60 * 1000)
    })
    expect(screen.getByText(WITHDRAW_TEXT)).toBeTruthy()
  })
})
