import type { ProductCheckoutPublic } from '@polar-sh/checkout/guards'
import { Client, schemas, unwrap } from '@polar-sh/client'
import { notFound } from 'next/navigation'
import { cache } from 'react'

const _getCheckoutById = async (
  api: Client,
  id: string,
): Promise<schemas['Checkout']> => {
  return unwrap(
    api.GET('/v1/checkouts/{id}', {
      params: {
        path: {
          id,
        },
      },
    }),
    {
      404: notFound,
      422: notFound,
    },
  )
}

// Tell React to memoize it for the duration of the request
export const getCheckoutById = cache(_getCheckoutById)

export const CheckoutStatusDisplayTitle: Record<
  schemas['CheckoutStatus'],
  string
> = {
  open: 'Open',
  confirmed: 'Confirmed',
  succeeded: 'Succeeded',
  expired: 'Expired',
  failed: 'Failed',
}

export const isOrderSummaryCollapsible = (
  checkout: ProductCheckoutPublic,
): boolean =>
  checkout.products.length === 1 &&
  !checkout.is_free_product_price &&
  (checkout.prices[checkout.product.id] ?? []).every(
    (price) => price.amount_type === 'fixed',
  )

export const isExpiredCheckoutError = (error: unknown): boolean =>
  typeof error === 'object' &&
  error !== null &&
  'error' in error &&
  error.error === 'ExpiredCheckoutError'

interface CheckoutDisplayParams {
  embed?: string
  theme?: string
  locale?: string
}

const withDisplayParams = (
  url: string,
  params: CheckoutDisplayParams,
): string => {
  const searchParams = new URLSearchParams()
  for (const key of ['embed', 'theme', 'locale'] as const) {
    const value = params[key]
    if (value) {
      searchParams.set(key, value)
    }
  }
  return searchParams.size > 0 ? `${url}?${searchParams}` : url
}

export const getOpenCheckoutRedirectURL = (
  checkout: Pick<schemas['CheckoutPublic'], 'url'>,
  params: CheckoutDisplayParams,
): string => withDisplayParams(checkout.url, params)

export const getClosedCheckoutRedirectURL = (
  checkout: Pick<
    schemas['CheckoutPublic'],
    'status' | 'client_secret' | 'url' | 'success_url'
  >,
  params: CheckoutDisplayParams,
): string => {
  const isInternalSuccessURL =
    checkout.success_url === `${checkout.url}/confirmation`
  if (checkout.status === 'succeeded' && !isInternalSuccessURL) {
    return checkout.success_url
  }

  return withDisplayParams(
    `/checkout/${checkout.client_secret}/confirmation`,
    params,
  )
}
