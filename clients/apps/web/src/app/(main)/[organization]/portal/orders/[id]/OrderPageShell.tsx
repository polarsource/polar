import { PortalBackLink } from '@/components/CustomerPortal/PortalPrimitives'
import { schemas } from '@polar-sh/client'
import { Avatar, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'
import { PoweredByPolar } from '../../PortalShell'

export const OrderPageShell = ({
  organization,
  backHref,
  children,
}: {
  organization: schemas['CustomerOrganization']
  backHref: string
  children: ReactNode
}) => (
  <Box
    minHeight="100vh"
    width="100%"
    justifyContent="center"
    backgroundColor="background-secondary"
    paddingHorizontal="l"
    paddingVertical={{ base: '2xl', md: '5xl' }}
  >
    <Box width="100%" maxWidth={540} flexDirection="column" rowGap="2xl">
      <Box flexDirection="column" rowGap="xl">
        <PortalBackLink href={backHref}>Back to customer portal</PortalBackLink>
        <Box alignItems="center" columnGap="m">
          <Avatar
            className="h-8 w-8 flex-none text-xs"
            avatar_url={organization.avatar_url}
            name={organization.display_name}
          />
          <Text variant="heading-xxs" as="span">
            {organization.display_name}
          </Text>
        </Box>
      </Box>
      {children}
      <Box justifyContent="center">
        <PoweredByPolar />
      </Box>
    </Box>
  </Box>
)
