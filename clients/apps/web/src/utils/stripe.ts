import { loadStripe, type Stripe } from '@stripe/stripe-js'

export const STRIPE_JS_URL = 'https://js.stripe.com/clover/stripe.js'

export const STRIPE_OPTIONS = {
  developerTools: { assistant: { enabled: false } },
}

declare global {
  interface Window {
    __polarStripe?: { key: string; promise: Promise<Stripe | null> }
  }
}

export const loadPolarStripe = () =>
  loadStripe(process.env.NEXT_PUBLIC_STRIPE_KEY || '', STRIPE_OPTIONS)

export const loadCheckoutStripe = (publishableKey: string) => {
  const early = typeof window === 'undefined' ? undefined : window.__polarStripe
  if (early?.key === publishableKey) {
    return early.promise.then(
      (stripe) => stripe ?? loadStripe(publishableKey, STRIPE_OPTIONS),
      () => loadStripe(publishableKey, STRIPE_OPTIONS),
    )
  }
  return loadStripe(publishableKey, STRIPE_OPTIONS)
}
