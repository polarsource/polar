import { getOrganizationDisplayName } from '@polar-sh/client'
import { AccountSetupProvider } from '@/providers/accountSetup'
import { getOrganizationBySlug } from '@/utils/organization'
import { getAuthenticatedUser } from '@/utils/user'
import { Metadata } from 'next'
import { notFound, redirect } from 'next/navigation'

export async function generateMetadata(props: {
  params: Promise<{ organization: string }>
}): Promise<Metadata> {
  const params = await props.params
  // Non-throwing: access is enforced in the layout, so metadata must not 404 a
  // member who needs to re-authenticate through SSO.
  const organization = await getOrganizationBySlug(params.organization)
  if (!organization) {
    return { title: 'Polar' }
  }
  return {
    title: {
      template: `%s | ${getOrganizationDisplayName(organization)} | Polar`,
      default: getOrganizationDisplayName(organization),
    },
  }
}

export default async function Layout(props: {
  params: Promise<{ organization: string }>
  children: React.ReactNode
}) {
  const params = await props.params
  const { children } = props
  const slug = params.organization

  const user = await getAuthenticatedUser()
  const memberOrganizations = user?.member_organizations ?? []

  const organization = user?.organizations?.find(
    (org) => org.platform_id === null && org.slug === slug,
  )
  if (!organization) {
    // Not accessible in this session. A member of an org that enforces SSO must
    // re-authenticate through SSO; a non-member gets a 404 (no leak).
    const membership = memberOrganizations.find(
      (org) => org.platform_id === null && org.slug === slug,
    )
    if (membership?.requires_sso) {
      redirect(`/auth/sso/${slug}`)
    }
    if (!membership) {
      notFound()
    }
    redirect('/dashboard')
  }

  return <AccountSetupProvider>{children}</AccountSetupProvider>
}
