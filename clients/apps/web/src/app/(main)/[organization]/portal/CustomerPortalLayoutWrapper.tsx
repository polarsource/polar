'use client'

import { requireOrganizationSlug } from '@/utils/organizationIdentity'
import { CustomerPortalProvider } from '@/components/CustomerPortal/CustomerPortalProvider'
import { schemas } from '@polar-sh/client'
import { TooltipProvider } from '@polar-sh/orbit'
import { useSearchParams } from 'next/navigation'

interface CustomerPortalLayoutWrapperProps {
  organization: schemas['CustomerOrganization']
  children: React.ReactNode
}

export function CustomerPortalLayoutWrapper({
  organization,
  children,
}: CustomerPortalLayoutWrapperProps) {
  const searchParams = useSearchParams()
  const token =
    searchParams.get('customer_session_token') ??
    searchParams.get('member_session_token') ??
    ''

  return (
    <CustomerPortalProvider
      token={token}
      organizationId={organization.id}
      organizationSlug={requireOrganizationSlug(organization.slug)}
      baseUrl={process.env.NEXT_PUBLIC_API_URL}
    >
      <TooltipProvider>{children}</TooltipProvider>
    </CustomerPortalProvider>
  )
}
