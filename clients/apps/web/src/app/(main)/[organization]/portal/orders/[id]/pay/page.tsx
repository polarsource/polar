import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { getServerSideAPI } from '@/utils/client/serverside'
import {
  getOrganizationOrNotFound,
  getPortalSignInURL,
} from '@/utils/customerPortal'
import { isCustomerOrder } from '@/utils/order'
import { unwrap } from '@polar-sh/client'
import { notFound, redirect } from 'next/navigation'
import PayPage from './PayPage'

export { generateMetadata } from '../page'

export default async function Page(props: {
  params: Promise<{ organization: string; id: string }>
  searchParams: Promise<{
    customer_session_token?: string
    member_session_token?: string
    locale?: string
  }>
}) {
  const resolvedSearchParams = await props.searchParams
  const { customer_session_token, member_session_token, ...searchParams } =
    resolvedSearchParams
  const params = await props.params
  const token = customer_session_token ?? member_session_token
  const api = await getServerSideAPI(token)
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
        redirect(
          `${getCustomerPortalPath(organization.slug)}?${new URLSearchParams(resolvedSearchParams)}`,
        ),
    },
  )

  if (!isCustomerOrder(order)) {
    notFound()
  }

  return (
    <PayPage
      organization={organization}
      order={order}
      customerSessionToken={token as string}
    />
  )
}
