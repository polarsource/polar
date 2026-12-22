import * as Sentry from '@sentry/nextjs'
import type { StripeError } from '@stripe/stripe-js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { reportNextActionFailure } from './stripeNextAction'

vi.mock('@sentry/nextjs', () => ({ captureMessage: vi.fn() }))

describe('reportNextActionFailure', () => {
  afterEach(() => vi.mocked(Sentry.captureMessage).mockReset())

  it('reports the error codes and intent without billing details', () => {
    const stripeError = {
      type: 'invalid_request_error',
      code: 'payment_intent_authentication_failure',
      message: 'We are unable to authenticate your payment method.',
      payment_intent: {
        id: 'pi_1',
        status: 'requires_payment_method',
        client_secret: 'pi_1_secret_x',
        last_payment_error: {
          type: 'invalid_request_error',
          code: 'payment_intent_authentication_failure',
          payment_method: {
            type: 'card',
            card: { brand: 'visa', country: 'NL' },
            billing_details: { email: 'buyer@example.com', name: 'Buyer' },
          },
        },
      },
    } as unknown as StripeError

    reportNextActionFailure({
      source: 'checkout_form',
      checkoutId: 'checkout_1',
      intentStatus: 'requires_payment_method',
      stripeError,
    })

    const [message, context] = vi.mocked(Sentry.captureMessage).mock.calls[0]
    expect(message).toBe(
      'Stripe next action failed: payment_intent_authentication_failure',
    )
    expect(context).toMatchObject({
      level: 'warning',
      tags: {
        stripe_error_code: 'payment_intent_authentication_failure',
        card_brand: 'visa',
        card_country: 'NL',
      },
      contexts: {
        stripe_next_action: {
          checkout_id: 'checkout_1',
          intent_id: 'pi_1',
          last_error_code: 'payment_intent_authentication_failure',
          payment_method_type: 'card',
        },
      },
    })
    const serialized = JSON.stringify(context)
    expect(serialized).not.toContain('buyer@example.com')
    expect(serialized).not.toContain('pi_1_secret_x')
  })

  it('reports a next action the buyer left unfinished', () => {
    reportNextActionFailure({
      source: 'checkout_form',
      checkoutId: 'checkout_1',
      intentStatus: 'requires_action',
    })

    expect(Sentry.captureMessage).toHaveBeenCalledWith(
      'Stripe next action failed: not_completed',
      expect.objectContaining({
        fingerprint: ['stripe-next-action', 'not_completed'],
      }),
    )
  })
})
