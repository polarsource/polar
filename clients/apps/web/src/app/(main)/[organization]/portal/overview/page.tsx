import { getServerSideAPI } from '@/utils/client/serverside'
import { LISTABLE_CUSTOMER_ORDER_STATUSES } from '@/utils/order'
import {
  getOrganizationOrNotFound,
  getPortalSignInURL,
} from '@/utils/customerPortal'
import type { Metadata } from 'next'
import { redirect } from 'next/navigation'
import { CustomerPortalPage } from '../CustomerPortalPage'
import OverviewPage from './OverviewPage'

const cacheConfig = {
  cache: 'no-store' as RequestCache,
  next: {
    tags: ['customer_portal'],
  },
}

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
  params: Promise<{ organization: string }>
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
  const { organization, products } = await getOrganizationOrNotFound(
    api,
    params.organization,
    searchParams,
  )

  const [
    {
      data: subscriptions,
      error: subscriptionsError,
      response: subscriptionsResponse,
    },
    {
      data: claimedSubscriptions,
      error: claimedSubscriptionsError,
      response: claimedSubscriptionsResponse,
    },
    { data: orders, response: ordersResponse },
  ] = await Promise.all([
    api.GET('/v1/customer-portal/subscriptions/', {
      params: {
        query: {
          limit: 100,
        },
      },
      ...cacheConfig,
    }),

    api.GET('/v1/customer-portal/seats/subscriptions', {
      params: {
        query: {
          limit: 100,
        },
      },
      ...cacheConfig,
    }),

    api.GET('/v1/customer-portal/orders/', {
      params: {
        query: {
          limit: 100,
          status: LISTABLE_CUSTOMER_ORDER_STATUSES,
        },
      },
      ...cacheConfig,
    }),
  ])

  if (
    subscriptionsResponse.status === 401 ||
    claimedSubscriptionsResponse.status === 401
  ) {
    redirect(getPortalSignInURL(organization.slug, 'overview', searchParams))
  }

  if (subscriptionsError) {
    throw subscriptionsError
  }

  if (claimedSubscriptionsError) {
    throw claimedSubscriptionsError
  }

  return (
    <CustomerPortalPage
      organization={organization}
      searchParams={resolvedSearchParams}
    >
      <OverviewPage
        organization={organization}
        products={products}
        subscriptions={subscriptions}
        claimedSubscriptions={claimedSubscriptions!}
        orders={ordersResponse.ok ? (orders?.items ?? []) : []}
        customerSessionToken={token as string}
      />
    </CustomerPortalPage>
  )
}
