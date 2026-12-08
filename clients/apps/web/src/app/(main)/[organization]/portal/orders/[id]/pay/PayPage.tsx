'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { PortalBackLink } from '@/components/CustomerPortal/PortalPrimitives'
import { OrderPayment } from '@/components/CustomerPortal/OrderPayment/OrderPayment'
import { createClientSideAPI } from '@/utils/client'
import { getOrganizationDisplayName, schemas } from '@polar-sh/client'
import { Avatar, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useSearchParams } from 'next/navigation'
import { PoweredByPolar } from '../../../PortalShell'

const PayPage = ({
  organization,
  order,
  customerSessionToken,
}: {
  organization: schemas['CustomerOrganization']
  order: schemas['CustomerOrder']
  customerSessionToken: string
}) => {
  const searchParams = useSearchParams()
  const api = createClientSideAPI(customerSessionToken)
  const backHref = `${getCustomerPortalPath(organization.slug)}/overview?${searchParams.toString()}`
  return (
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
          <PortalBackLink href={backHref}>
            Back to customer portal
          </PortalBackLink>
          <Box alignItems="center" columnGap="m">
            <Avatar
              className="h-8 w-8 flex-none text-xs"
              avatar_url={organization.avatar_url}
              name={getOrganizationDisplayName(organization)}
            />
            <Text variant="heading-xxs" as="span">
              {getOrganizationDisplayName(organization)}
            </Text>
          </Box>
        </Box>
        <OrderPayment api={api} order={order} doneHref={backHref} />
        <Box justifyContent="center">
          <PoweredByPolar />
        </Box>
      </Box>
    </Box>
  )
}

export default PayPage
