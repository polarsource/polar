import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationOrNotFound } from '@/utils/customerPortal'
import type { Metadata } from 'next'
import RequestPage from './RequestPage'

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
    email?: string
    logged_out?: string
    return_to?: string
  }>
}) {
  const searchParams = await props.searchParams
  const params = await props.params
  const api = await getServerSideAPI(searchParams.customer_session_token)
  const { organization } = await getOrganizationOrNotFound(
    api,
    params.organization,
  )

  return (
    <RequestPage
      organization={organization}
      email={searchParams.email}
      loggedOut={searchParams.logged_out === 'true'}
      returnTo={searchParams.return_to}
    />
  )
}
