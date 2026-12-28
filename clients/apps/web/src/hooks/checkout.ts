import { getCustomerPortalRequestPath } from '@/utils/customerPortalPath'
import { PolarEmbedCheckout } from '@polar-sh/checkout/embed'
import type { schemas } from '@polar-sh/client'
import { useRouter } from 'next/navigation'
import { useCallback } from 'react'

// Kept outside React so it survives the client-side navigation from the
// checkout to its confirmation page, which would otherwise report it again.
const reportedCheckouts = new Set<string>()

export const isCheckoutSuccessReported = (
  checkout: schemas['CheckoutPublic'],
) => reportedCheckouts.has(checkout.client_secret)

export const useCheckoutConfirmedRedirect = (
  embed: boolean,
  theme?: 'light' | 'dark',
  listenFulfillment?: () => Promise<void>,
) => {
  const router = useRouter()
  return useCallback(
    async (
      checkout: schemas['CheckoutPublic'],
      customerSessionToken: string | null | undefined,
    ) => {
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

      if (isInternalSuccessURL) {
        if (embed) {
          parsedURL.searchParams.set('embed', 'true')
          if (theme) {
            parsedURL.searchParams.set('theme', theme)
          }
        }
      }

      if (customerSessionToken) {
        parsedURL.searchParams.set(
          'customer_session_token',
          customerSessionToken,
        )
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
        reportedCheckouts.add(checkout.client_secret)
      }

      // If we don't have a customer session token, redirect to customer portal login
      // instead of internal success URL. The portal can't be framed, so embeds
      // stay on the confirmation page, which links to it.
      if (
        !embed &&
        isInternalSuccessURL &&
        !customerSessionToken &&
        checkout.organization.has_hosted_portal
      ) {
        router.push(
          getCustomerPortalRequestPath(
            checkout.organization.slug,
            checkout.customer_email,
            parsedURL.searchParams,
          ),
        )
        return
      }

      if (isInternalSuccessURL || !embed) {
        router.push(parsedURL.toString())
      }
    },
    [router, embed, theme, listenFulfillment],
  )
}
