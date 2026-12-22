import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { getServerSideAPI } from '@/utils/client/serverside'
import {
  getOrganizationOrNotFound,
  getPortalSignInURL,
} from '@/utils/customerPortal'
import { isCustomerOrder } from '@/utils/order'
import { unwrap } from '@polar-sh/client'
import { notFound, redirect } from 'next/navigation'
import ConfirmationPage from './ConfirmationPage'

export { generateMetadata } from '../page'

// Stripe appends these when it sends the customer back from their bank
const STRIPE_REDIRECT_PARAMS = [
  'payment_intent',
  'payment_intent_client_secret',
  'setup_intent',
  'setup_intent_client_secret',
  'redirect_status',
]

export default async function Page(props: {
  params: Promise<{ organization: string; id: string }>
  searchParams: Promise<{
    customer_session_token?: string
    member_session_token?: string
    locale?: string
    payment_intent_client_secret?: string
    setup_intent_client_secret?: string
  }>
}) {
  const resolvedSearchParams = await props.searchParams
  const {
    customer_session_token,
    member_session_token,
    payment_intent_client_secret,
    setup_intent_client_secret,
  } = resolvedSearchParams
  const params = await props.params
  const portalSearchParams = new URLSearchParams(resolvedSearchParams)
  STRIPE_REDIRECT_PARAMS.forEach((param) => portalSearchParams.delete(param))
  const portalQuery = portalSearchParams.toString()
  const payHref = `${getCustomerPortalPath(params.organization)}/orders/${params.id}/pay?${portalQuery}`

  const clientSecret =
    payment_intent_client_secret ?? setup_intent_client_secret
  if (!clientSecret) {
    redirect(payHref)
  }

  const token = customer_session_token ?? member_session_token
  const api = await getServerSideAPI(token)
  const searchParams = Object.fromEntries(portalSearchParams)
  delete searchParams.customer_session_token
  delete searchParams.member_session_token
  const { organization } = await getOrganizationOrNotFound(
    api,
    params.organization,
    searchParams,
  )

  const order = await unwrap(
    api.GET('/v1/customer-portal/orders/{id}', {
      params: { path: { id: params.id } },
      cache: 'no-cache',
      next: { tags: [`customer_portal`] },
    }),
    {
      404: notFound,
      422: notFound,
      401: () =>
        redirect(
          getPortalSignInURL(
            organization.slug,
            `orders/${params.id}/pay`,
            searchParams,
          ),
        ),
      403: () =>
        redirect(`${getCustomerPortalPath(organization.slug)}?${portalQuery}`),
    },
  )

  if (!isCustomerOrder(order)) {
    notFound()
  }

  return (
    <ConfirmationPage
      organization={organization}
      order={order}
      customerSessionToken={token as string}
      clientSecret={clientSecret}
      portalQuery={portalQuery}
    />
  )
}
