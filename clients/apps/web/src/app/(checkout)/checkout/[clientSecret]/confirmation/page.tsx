import { getCustomerPortalRequestPath } from '@/utils/customerPortalPath'
import { CheckoutConfirmation } from '@/components/Checkout/CheckoutConfirmation'
import CheckoutLayout from '@/components/Checkout/CheckoutLayout'
import { getServerURL } from '@/utils/api'
import { getLocaleDirection } from '@polar-sh/i18n'
import { getSSRHeaders } from '@/utils/client'
import { resolveLocale } from '@/utils/i18n'
import {
  ClientResponseError,
  NotFoundResponseError,
  createClient,
  unwrap,
} from '@polar-sh/client'
import { headers } from 'next/headers'
import { notFound, redirect } from 'next/navigation'

export default async function Page(props: {
  params: Promise<{ clientSecret: string }>
  searchParams: Promise<{
    embed?: string
    theme?: 'light' | 'dark'
    locale?: string
    customer_session_token?: string
  }>
}) {
  const searchParams = await props.searchParams

  const { theme, locale: _locale, customer_session_token } = searchParams
  // Payment redirects return here without `embed`, so also detect the iframe.
  const embed =
    searchParams.embed === 'true' ||
    (await headers()).get('Sec-Fetch-Dest') === 'iframe'

  const params = await props.params

  const { clientSecret } = params

  const client = createClient(getServerURL(), undefined, getSSRHeaders())

  let customerSessionToken = customer_session_token
  let checkout
  try {
    checkout = await unwrap(
      client.GET('/v1/checkouts/client/{client_secret}', {
        params: { path: { client_secret: clientSecret } },
      }),
    )
  } catch (error) {
    if (error instanceof NotFoundResponseError) {
      notFound()
    } else if (
      error instanceof ClientResponseError &&
      (error.response.status === 403 || error.response.status === 410)
    ) {
      notFound() // TODO: show expired checkout page
    } else {
      throw error
    }
  }

  if (checkout.status === 'open') {
    redirect(checkout.url)
  }

  if (
    checkout.status === 'succeeded' &&
    customer_session_token &&
    checkout.organization.has_hosted_portal
  ) {
    const { response } = await createClient(
      getServerURL(),
      customer_session_token,
      getSSRHeaders(),
    ).GET('/v1/customer-portal/customers/me')
    if (response.status === 401) {
      // The portal can't be framed, so embeds fall back to the confirmation
      // page without a session.
      if (!embed) {
        redirect(
          getCustomerPortalRequestPath(
            checkout.organization.slug,
            checkout.customer_email,
          ),
        )
      }
      customerSessionToken = undefined
    }
  }

  const locale = await resolveLocale(_locale, checkout.locale)

  return (
    <CheckoutLayout
      checkout={checkout}
      embed={embed}
      theme={theme}
      dir={getLocaleDirection(locale)}
    >
      <CheckoutConfirmation
        checkout={checkout}
        embed={embed}
        theme={theme}
        locale={locale}
        customerSessionToken={customerSessionToken}
      />
    </CheckoutLayout>
  )
}
