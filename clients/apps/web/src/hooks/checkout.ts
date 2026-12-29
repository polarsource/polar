import { PolarEmbedCheckout } from '@polar-sh/checkout/embed'
import type { schemas } from '@polar-sh/client'
import { usePathname, useRouter } from 'next/navigation'
import { useCallback } from 'react'

export const useCheckoutConfirmedRedirect = (
  embed: boolean,
  theme?: 'light' | 'dark',
  listenFulfillment?: () => Promise<void>,
) => {
  const router = useRouter()
  const pathname = usePathname()
  return useCallback(
    async (checkout: schemas['CheckoutPublic']) => {
      if (checkout.embed_origin) {
        PolarEmbedCheckout.postMessage(
          {
            event: 'confirmed',
          },
          checkout.embed_origin,
        )
      }

      const parsedURL = new URL(checkout.success_url)

      // For our built-in success URL, checkout.success_url is `${checkout.url}/confirmation`
      const isInternalSuccessURL = checkout.success_url.startsWith(checkout.url)

      if (isInternalSuccessURL && embed) {
        parsedURL.searchParams.set('embed', 'true')
        if (theme) {
          parsedURL.searchParams.set('theme', theme)
        }
      }

      // Wait for actual payment fulfillment before declaring success when
      // either the redirect destination can't observe in flight state
      // (external success URL) or a merchant is listening on the parent
      // page (embed_origin). confirm() returning only means the payment
      // intent was dispatched to Stripe.
      // Without this gate, embed_origin receives a success postMessage on
      // a non-terminal state and merchants treat declined payments as
      // completed purchases.
      if ((!isInternalSuccessURL || embed) && listenFulfillment) {
        try {
          await listenFulfillment()
        } catch {
          // Fulfillment didn't complete within the timeout. Fall back to
          // our /confirmation page where the live state is rendered. Don't
          // emit a `success` postMessage to the merchant.
          router.push(
            `/checkout/${checkout.client_secret}/confirmation?${parsedURL.searchParams}`,
          )
          return
        }
      }

      if (checkout.embed_origin) {
        PolarEmbedCheckout.postMessage(
          {
            event: 'success',
            successURL: parsedURL.toString(),
            redirect: !isInternalSuccessURL,
          },
          checkout.embed_origin,
        )
      }

      if (isInternalSuccessURL ? pathname !== parsedURL.pathname : !embed) {
        router.push(parsedURL.toString())
      }
    },
    [router, pathname, embed, theme, listenFulfillment],
  )
}
