import { useCustomerOrderPay } from '@/hooks/queries/customerPortal'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { type Client, type schemas } from '@polar-sh/client'
import type { Stripe, StripeElements } from '@stripe/stripe-js'
import { useEffect, useRef, useState } from 'react'

export const POLL_INTERVAL_MS = 2000
export const MAX_POLL_ATTEMPTS = 60

const PAYMENT_FAILED =
  'Your payment failed. Try again or use another payment method.'
const PAYMENT_NOT_COMPLETED = "Your payment wasn't completed. Try again."

// Stripe appends these when it sends the customer back from their bank
const REDIRECT_PARAMS = [
  'payment_intent',
  'payment_intent_client_secret',
  'setup_intent',
  'setup_intent_client_secret',
  'redirect_status',
]

export type OrderPaymentSource =
  | { elements: StripeElements }
  | { paymentMethodId: string }
  | null

export type OrderPaymentState =
  | { status: 'idle' }
  | { status: 'paying' }
  | { status: 'confirming' }
  | { status: 'succeeded' }
  | { status: 'failed'; error: string }

const EMPTY_BILLING_DETAILS = {
  name: null,
  email: null,
  phone: null,
  address: {
    line1: null,
    line2: null,
    postal_code: null,
    city: null,
    state: null,
    country: null,
  },
}

// The intent can't succeed without a new payment method, so no webhook will mark
// the order as paid. A pending order stays pending, so polling can't tell.
const FAILED_INTENT_STATUSES = ['requires_payment_method', 'canceled']

export const getRedirectClientSecret = (search: URLSearchParams) =>
  search.get('payment_intent_client_secret') ??
  search.get('setup_intent_client_secret')

const getReturnUrl = () => {
  const url = new URL(window.location.href)
  REDIRECT_PARAMS.forEach((param) => url.searchParams.delete(param))
  return url.toString()
}

const getPayBody = async (
  stripe: Stripe | null,
  source: OrderPaymentSource,
): Promise<schemas['CustomerOrderPay'] | { error: string }> => {
  if (source === null) {
    return {}
  }
  if ('paymentMethodId' in source) {
    return {
      payment_method_id: source.paymentMethodId,
      return_url: getReturnUrl(),
    }
  }
  if (!stripe) {
    return { error: 'The payment form failed to load. Refresh the page.' }
  }
  const { error: submitError } = await source.elements.submit()
  if (submitError) {
    return { error: submitError.message || 'Check your payment details.' }
  }
  // Billing details come from the order, so Stripe mustn't collect them
  const { confirmationToken, error } = await stripe.createConfirmationToken({
    elements: source.elements,
    params: {
      payment_method_data: { billing_details: EMPTY_BILLING_DETAILS },
    },
  })
  if (error || !confirmationToken) {
    return { error: error?.message || 'Check your payment details.' }
  }
  return {
    payment_processor: 'stripe',
    confirmation_token_id: confirmationToken.id,
    return_url: getReturnUrl(),
  }
}

const retrieveIntent = async (
  stripe: Stripe,
  clientSecret: string,
): Promise<
  { status: string; lastError?: string } | { error: string | undefined }
> => {
  if (clientSecret.startsWith('seti_')) {
    const { setupIntent, error } =
      await stripe.retrieveSetupIntent(clientSecret)
    return setupIntent
      ? {
          status: setupIntent.status,
          lastError: setupIntent.last_setup_error?.message,
        }
      : { error: error?.message }
  }
  const { paymentIntent, error } =
    await stripe.retrievePaymentIntent(clientSecret)
  return paymentIntent
    ? {
        status: paymentIntent.status,
        lastError: paymentIntent.last_payment_error?.message,
      }
    : { error: error?.message }
}

const getConfirmedState = async (
  api: Client,
  orderId: string,
): Promise<OrderPaymentState | null> => {
  const { data: order } = await api.GET('/v1/customer-portal/orders/{id}', {
    params: { path: { id: orderId } },
  })
  if (order?.status === 'paid') {
    return { status: 'succeeded' }
  }
  if (order?.status === 'draft') {
    return { status: 'failed', error: PAYMENT_FAILED }
  }
  return null
}

export const useOrderPayment = ({
  api,
  orderId,
  onSucceeded,
}: {
  api: Client
  orderId: string
  onSucceeded: () => void
}) => {
  const payOrder = useCustomerOrderPay(api)
  const [state, setState] = useState<OrderPaymentState>({ status: 'idle' })
  const onSucceededRef = useRef(onSucceeded)
  const resumedRef = useRef(false)

  useEffect(() => {
    onSucceededRef.current = onSucceeded
  })

  useEffect(() => {
    if (state.status !== 'confirming') {
      return
    }
    let attempts = 0
    const interval = setInterval(async () => {
      attempts++
      const confirmed = await getConfirmedState(api, orderId).catch(() => null)
      if (confirmed) {
        clearInterval(interval)
        setState(confirmed)
        if (confirmed.status === 'succeeded') {
          onSucceededRef.current()
        }
      } else if (attempts >= MAX_POLL_ATTEMPTS) {
        clearInterval(interval)
        setState({
          status: 'failed',
          error:
            'Your payment is still being confirmed. Check back in a few minutes.',
        })
      }
    }, POLL_INTERVAL_MS)
    return () => clearInterval(interval)
  }, [state.status, api, orderId])

  const fail = (error: string) => setState({ status: 'failed', error })

  const pay = async (stripe: Stripe | null, source: OrderPaymentSource) => {
    setState({ status: 'paying' })

    const body = await getPayBody(stripe, source)
    if ('error' in body) {
      fail(body.error)
      return
    }

    try {
      const { data: order, error } = await payOrder.mutateAsync({
        id: orderId,
        body,
      })
      if (error || !order) {
        fail(extractApiErrorMessage(error ?? {}, PAYMENT_FAILED))
        return
      }

      const metadata = order.payment_processor_metadata
      if (FAILED_INTENT_STATUSES.includes(metadata.intent_status)) {
        fail(PAYMENT_FAILED)
        return
      }
      if (metadata.intent_status === 'requires_action') {
        if (!stripe || !metadata.intent_client_secret) {
          fail('Your payment needs to be authorized. Refresh and try again.')
          return
        }
        const result = await stripe.handleNextAction({
          clientSecret: metadata.intent_client_secret,
        })
        if (result.error) {
          fail(result.error.message || PAYMENT_FAILED)
          return
        }
        const intentError = result.paymentIntent
          ? result.paymentIntent.last_payment_error
          : result.setupIntent?.last_setup_error
        const intentStatus = (result.paymentIntent ?? result.setupIntent)
          ?.status
        if (intentStatus && FAILED_INTENT_STATUSES.includes(intentStatus)) {
          fail(intentError?.message || PAYMENT_FAILED)
          return
        }
        // Dismissed, e.g. a closed 3DS pop-up or QR code. The next attempt cancels it.
        if (intentStatus === 'requires_action') {
          fail(PAYMENT_NOT_COMPLETED)
          return
        }
      }
      setState({ status: 'confirming' })
    } catch {
      fail('Network error. Check your connection and try again.')
    }
  }

  const resume = async (stripe: Stripe) => {
    const clientSecret = getRedirectClientSecret(
      new URLSearchParams(window.location.search),
    )
    if (!clientSecret || resumedRef.current) {
      return
    }
    resumedRef.current = true
    window.history.replaceState(null, '', getReturnUrl())
    setState({ status: 'paying' })

    try {
      const intent = await retrieveIntent(stripe, clientSecret)
      if ('error' in intent) {
        fail(intent.error || PAYMENT_FAILED)
        return
      }
      if (FAILED_INTENT_STATUSES.includes(intent.status)) {
        fail(intent.lastError || PAYMENT_FAILED)
        return
      }
      if (intent.status === 'requires_action') {
        fail(PAYMENT_NOT_COMPLETED)
        return
      }
      setState({ status: 'confirming' })
    } catch {
      fail('Network error. Check your connection and try again.')
    }
  }

  const clearError = () =>
    setState((current) =>
      current.status === 'failed' ? { status: 'idle' } : current,
    )

  return { state, pay, resume, clearError }
}
