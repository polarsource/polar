import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { getServerSideAPI } from '@/utils/client/serverside'
import {
  getOrganizationOrNotFound,
  getPortalSignInURL,
} from '@/utils/customerPortal'
import { isCustomerOrder } from '@/utils/order'
import { unwrap } from '@polar-sh/client'
import type { Metadata } from 'next'
import { notFound, redirect } from 'next/navigation'
import { CustomerPortalPage } from '../../CustomerPortalPage'
import OrdersPage from './OrdersPage'

export async function generateMetadata(props: {
  params: Promise<{ organization: string }>
}): Promise<Metadata> {
  const params = await props.params
  const api = await getServerSideAPI()
  const { organization } = await getOrganizationOrNotFound(
    api,
    params.organization,
  )

  return {
    title: `Customer portal | ${organization.display_name}`, // " | Polar is added by the template"
    openGraph: {
      title: `Customer portal | ${organization.display_name} on Polar`,
      description: `Customer portal | ${organization.display_name} on Polar`,
      siteName: 'Polar',
      type: 'website',
      images: [
        {
          url: `https://polar.sh/og?org=${organization.slug}`,
          width: 1200,
          height: 630,
        },
      ],
    },
    twitter: {
      images: [
        {
          url: `https://polar.sh/og?org=${organization.slug}`,
          width: 1200,
          height: 630,
          alt: `${organization.display_name} on Polar`,
        },
      ],
      card: 'summary_large_image',
      title: `Customer portal | ${organization.display_name} on Polar`,
      description: `Customer portal | ${organization.display_name} on Polar`,
    },
  }
}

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
      params: {
        path: {
          id: params.id,
        },
      },
      cache: 'no-cache',
      next: {
        tags: [`customer_portal`],
      },
    }),
    {
      404: notFound,
      422: notFound,
      401: () =>
        redirect(
          getPortalSignInURL(
            organization.slug,
            `orders/${params.id}`,
            searchParams,
          ),
        ),
      // Member doesn't have billing permissions - redirect to overview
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
    <CustomerPortalPage
      organization={organization}
      searchParams={resolvedSearchParams}
    >
      <OrdersPage order={order} customerSessionToken={token as string} />
    </CustomerPortalPage>
  )
}
