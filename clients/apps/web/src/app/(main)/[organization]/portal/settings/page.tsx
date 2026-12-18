import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { CustomerPortalSettings } from '@/components/CustomerPortal/CustomerPortalSettings'
import { getServerSideAPI } from '@/utils/client/serverside'
import {
  getOrganizationOrNotFound,
  getPortalSignInURL,
  hasBillingPermission,
} from '@/utils/customerPortal'
import type { Metadata } from 'next'
import { redirect } from 'next/navigation'
import { CustomerPortalPage } from '../CustomerPortalPage'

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

  const { organization } = await getOrganizationOrNotFound(
    api,
    params.organization,
    searchParams,
  )

  const { response: customerResponse } = await api.GET(
    '/v1/customer-portal/customers/me',
    { cache: 'no-store' },
  )

  if (customerResponse.status === 401) {
    redirect(getPortalSignInURL(organization.slug, 'settings', searchParams))
  }

  const { data: authenticatedUser } = await api.GET(
    '/v1/customer-portal/customer-session/user',
    { cache: 'no-store' },
  )

  if (!hasBillingPermission(authenticatedUser)) {
    redirect(
      `${getCustomerPortalPath(organization.slug)}?${new URLSearchParams(resolvedSearchParams)}`,
    )
  }

  return (
    <CustomerPortalPage
      organization={organization}
      searchParams={resolvedSearchParams}
    >
      <CustomerPortalSettings
        customerSessionToken={token}
        organization={organization}
      />
    </CustomerPortalPage>
  )
}
