import * as Sentry from '@sentry/nextjs'
import type { StripeError } from '@stripe/stripe-js'
import { STRIPE_JS_URL } from './stripe'

interface NextActionFailure {
  source: 'checkout_form' | 'checkout_confirmation'
  checkoutId: string
  intentStatus: string | undefined
  stripeError?: StripeError
}

// Only identifiers and error codes: the intent's payment method carries billing details.
export const reportNextActionFailure = ({
  source,
  checkoutId,
  intentStatus,
  stripeError,
}: NextActionFailure) => {
  const intent = stripeError?.payment_intent ?? stripeError?.setup_intent
  const lastError =
    stripeError?.payment_intent?.last_payment_error ??
    stripeError?.setup_intent?.last_setup_error
  const card = lastError?.payment_method?.card
  const code = stripeError?.code ?? (stripeError ? 'unknown' : 'not_completed')

  Sentry.captureMessage(`Stripe next action failed: ${code}`, {
    level: 'warning',
    fingerprint: ['stripe-next-action', code],
    tags: {
      next_action_source: source,
      stripe_error_type: stripeError?.type,
      stripe_error_code: code,
      stripe_decline_code: stripeError?.decline_code,
      intent_status: intentStatus,
      card_brand: card?.brand,
      card_country: card?.country ?? undefined,
    },
    contexts: {
      stripe_next_action: {
        checkout_id: checkoutId,
        intent_id: intent?.id,
        intent_status: intentStatus,
        error_type: stripeError?.type,
        error_code: stripeError?.code,
        decline_code: stripeError?.decline_code,
        error_message: stripeError?.message,
        last_error_type: lastError?.type,
        last_error_code: lastError?.code,
        last_error_decline_code: lastError?.decline_code,
        payment_method_type: lastError?.payment_method?.type,
        stripe_js: STRIPE_JS_URL,
      },
    },
  })
}
