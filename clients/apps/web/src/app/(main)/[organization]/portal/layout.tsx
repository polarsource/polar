import { Metadata } from 'next'

import { Toaster } from '@/components/Toast/Toaster'
import { getServerSideAPI } from '@/utils/client/serverside'
import {
  getOrganizationOrNotFound,
  getPortalPathForCurrentSlug,
} from '@/utils/customerPortal'
import { POLAR_REQUEST_PATH_HEADER } from '@/utils/login'
import { headers } from 'next/headers'
import { permanentRedirect } from 'next/navigation'
import { CustomerPortalLayoutWrapper } from './CustomerPortalLayoutWrapper'

export const metadata: Metadata = {
  robots: {
    index: false,
    follow: false,
  },
}

export const dynamic = 'force-dynamic'

export default async function Layout(props: {
  params: Promise<{ organization: string }>
  children: React.ReactNode
}) {
  const params = await props.params

  const { children } = props

  const api = await getServerSideAPI()
  const { organization } = await getOrganizationOrNotFound(
    api,
    params.organization,
  )

  // Old slug the organization still reserves
  if (organization.slug && organization.slug !== params.organization) {
    permanentRedirect(
      getPortalPathForCurrentSlug(
        (await headers()).get(POLAR_REQUEST_PATH_HEADER),
        params.organization,
        organization.slug,
      ),
    )
  }

  return (
    <div className="flex min-h-screen grow flex-col">
      <CustomerPortalLayoutWrapper organization={organization}>
        {children}
      </CustomerPortalLayoutWrapper>
      <Toaster />
    </div>
  )
}
