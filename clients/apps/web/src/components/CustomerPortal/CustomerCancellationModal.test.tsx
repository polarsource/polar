import {
  useCustomerCancelSubscription,
  useCustomerOrderPreview,
  useCustomerRevokeSubscription,
} from '@/hooks/queries/customerPortal'
import { createOrderPreviewResponse } from '@/test-utils/orderPreview'
import { Client, schemas } from '@polar-sh/client'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import CustomerCancellationModal from './CustomerCancellationModal'

vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerOrderPreview: vi.fn(),
  useCustomerRevokeSubscription: vi.fn(),
}))

vi.mock('@/app/actions', () => ({ default: vi.fn() }))

vi.mock('next/navigation', () => ({
  useRouter: () => ({ refresh: vi.fn() }),
}))

const revoke = vi.fn()
const cancel = vi.fn()

const subscription = (status: schemas['SubscriptionStatus']) =>
  ({ id: 'subscription-1', status }) as schemas['CustomerSubscription']

const mockPreview = (
  data: schemas['CustomerOrderPreviewResponse'] | undefined,
) =>
  vi.mocked(useCustomerOrderPreview).mockReturnValue({
    data,
  } as unknown as ReturnType<typeof useCustomerOrderPreview>)

const voided = (dueAmount: number) =>
  createOrderPreviewResponse({
    voided_orders: [{ due_amount: dueAmount } as schemas['Order']],
  }) as unknown as schemas['CustomerOrderPreviewResponse']

const renderModal = (status: schemas['SubscriptionStatus']) =>
  render(
    <CustomerCancellationModal
      isShown
      hide={vi.fn()}
      api={{} as Client}
      subscription={subscription(status)}
      cancelSubscription={
        {
          mutateAsync: cancel,
          isPending: false,
        } as unknown as ReturnType<typeof useCustomerCancelSubscription>
      }
    />,
  )

describe('CustomerCancellationModal', () => {
  beforeEach(() => {
    revoke.mockReset().mockResolvedValue({ error: undefined })
    cancel.mockReset().mockResolvedValue({ error: undefined })
    vi.mocked(useCustomerRevokeSubscription).mockReturnValue({
      mutateAsync: revoke,
      isPending: false,
    } as unknown as ReturnType<typeof useCustomerRevokeSubscription>)
  })

  it('revokes a past-due subscription whose payment would be voided', async () => {
    mockPreview(voided(1500))

    renderModal('past_due')

    expect(
      screen.getByText("Your latest payment didn't go through"),
    ).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel now' }))
    await waitFor(() => expect(revoke).toHaveBeenCalled())
    expect(cancel).not.toHaveBeenCalled()
    expect(useCustomerOrderPreview).toHaveBeenLastCalledWith(
      {},
      'subscription-1',
      { revoke: true },
      true,
    )
  })

  it('cancels at period end when no payment would be voided', async () => {
    mockPreview(
      createOrderPreviewResponse() as unknown as schemas['CustomerOrderPreviewResponse'],
    )

    renderModal('past_due')

    expect(
      screen.queryByText("Your latest payment didn't go through"),
    ).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))
    await waitFor(() => expect(cancel).toHaveBeenCalled())
    expect(revoke).not.toHaveBeenCalled()
  })

  it('blocks a past-due cancellation until the preview has loaded', () => {
    mockPreview(undefined)

    renderModal('past_due')

    const button = screen.getByRole('button', {
      name: 'Cancel subscription',
    }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
  })

  it('cancels an active subscription without previewing a revoke', async () => {
    mockPreview(undefined)

    renderModal('active')

    expect(useCustomerOrderPreview).toHaveBeenLastCalledWith(
      {},
      'subscription-1',
      { revoke: true },
      false,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))
    await waitFor(() => expect(cancel).toHaveBeenCalled())
  })
})
