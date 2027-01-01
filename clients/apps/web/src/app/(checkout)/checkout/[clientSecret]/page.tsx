import { getPublicServerURL, getServerURL } from '@/utils/api'
import { getSSRHeaders } from '@/utils/client'
import { resolveCheckoutLocale } from '@/utils/i18n'
import {
  CheckoutFormProvider,
  CheckoutProvider,
} from '@polar-sh/checkout/providers'
import {
  ClientResponseError,
  NotFoundResponseError,
  createClient,
  unwrap,
} from '@polar-sh/client'
import type { Metadata } from 'next'
import { notFound, redirect } from 'next/navigation'
import { cache } from 'react'
import CheckoutPage from './CheckoutPage'
import { StripeEarlyInit } from './StripeEarlyInit'

const client = createClient(getServerURL(), undefined, getSSRHeaders())

const getCheckout = cache((clientSecret: string) =>
  client.GET('/v1/checkouts/client/{client_secret}', {
    params: { path: { client_secret: clientSecret } },
  }),
)

export async function generateMetadata(props: {
  params: Promise<{ clientSecret: string }>
}): Promise<Metadata> {
  const params = await props.params
  const { clientSecret } = params

  const { data: checkout } = await getCheckout(clientSecret)

  if (!checkout?.product) {
    return { title: 'Checkout | Polar' }
  }

  return {
    title: `${checkout.organization.display_name} | ${checkout.product.name}`,
  }
}

export default async function Page(props: {
  params: Promise<{ clientSecret: string }>
  searchParams: Promise<{
    embed?: string
    theme?: 'light' | 'dark'
    locale?: string
  }>
}) {
  const searchParams = await props.searchParams

  const { embed: _embed, theme, locale: _locale } = searchParams

  const params = await props.params

  const { clientSecret } = params

  const embed = _embed === 'true'

  let checkout
  try {
    checkout = await unwrap(getCheckout(clientSecret))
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

  if (checkout.status === 'succeeded') {
    redirect(checkout.success_url)
  }

  if (checkout.status !== 'open') {
    redirect(`/checkout/${checkout.client_secret}/confirmation`)
  }

  const locale = await resolveCheckoutLocale(checkout, _locale)

  return (
    <>
      {checkout.payment_processor === 'stripe' &&
        checkout.is_payment_form_required && (
          <StripeEarlyInit
            publishableKey={checkout.payment_processor_metadata.publishable_key}
          />
        )}
      <CheckoutProvider
        clientSecret={checkout.client_secret}
        initialCheckout={checkout}
        serverURL={getPublicServerURL()}
      >
        <CheckoutFormProvider locale={locale}>
          <CheckoutPage theme={theme} embed={embed} locale={locale} />
        </CheckoutFormProvider>
      </CheckoutProvider>
    </>
  )
}
