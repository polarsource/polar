import { schemas } from '@polar-sh/client'
import { Navigation } from './Navigation'
import { PortalShell } from './PortalShell'

export function CustomerPortalPage({
  organization,
  children,
}: {
  organization: schemas['CustomerOrganization']
  children: React.ReactNode
}) {
  return (
    <PortalShell
      organization={organization}
      sidebar={<Navigation organization={organization} />}
    >
      {children}
    </PortalShell>
  )
}
