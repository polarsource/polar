import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import {
  canRetryOrderPayment,
  isCustomerOrder,
  isReactivationOrder,
} from './order'

const order = (
  subscription: Partial<schemas['CustomerOrderSubscription']> | null,
): schemas['CustomerOrder'] =>
  ({
    status: 'pending',
    next_payment_attempt_at: '2026-11-28T00:00:00Z',
    subscription:
      subscription === null ? null : { ended_at: null, ...subscription },
  }) as schemas['CustomerOrder']

describe('isCustomerOrder', () => {
  it('accepts a full customer order', () => {
    expect(isCustomerOrder({ ...order(null), items: [] })).toBe(true)
  })

  it('rejects a recovery order even if it includes line items', () => {
    const recovery: schemas['PaymentRecoveryOrder'] = {
      type: 'payment_recovery_order',
      status: 'pending',
      currency: 'usd',
      due_amount: 1200,
      payment_processor_metadata: {},
    }
    const withItems = { ...recovery, items: [] }
    expect(isCustomerOrder(withItems)).toBe(false)
  })
})

describe('canRetryOrderPayment', () => {
  it('allows a pending order of an active subscription', () => {
    expect(canRetryOrderPayment(order({}))).toBe(true)
  })

  it('allows a pending order with no retry scheduled', () => {
    expect(
      canRetryOrderPayment({
        ...order({}),
        next_payment_attempt_at: null,
      }),
    ).toBe(true)
  })

  it('refuses a pending order whose subscription has ended', () => {
    expect(
      canRetryOrderPayment(order({ ended_at: '2026-11-20T00:00:00Z' })),
    ).toBe(false)
  })

  it('refuses a pending order without a subscription', () => {
    expect(canRetryOrderPayment(order(null))).toBe(false)
  })
})

describe('isReactivationOrder', () => {
  it.each(['draft', 'pending'] as const)(
    'recognizes a %s order of an ended trial',
    (status) => {
      expect(
        isReactivationOrder({
          ...order({ status: 'trial_ended' }),
          status,
        }),
      ).toBe(true)
    },
  )

  it('refuses a draft order of an active subscription', () => {
    expect(
      isReactivationOrder({ ...order({ status: 'active' }), status: 'draft' }),
    ).toBe(false)
  })

  it('refuses a draft order without a subscription', () => {
    expect(isReactivationOrder({ ...order(null), status: 'draft' })).toBe(false)
  })
})
