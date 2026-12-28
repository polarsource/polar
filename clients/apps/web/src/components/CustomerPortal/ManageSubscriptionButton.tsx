'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'

export const ManageSubscriptionButton = ({
  organizationSlug,
  subscriptionId,
  variant,
  onClick,
}: {
  organizationSlug: string
  subscriptionId: string
  variant: 'default' | 'secondary'
  onClick: () => void
}) => {
  const searchParams = useSearchParams()

  return (
    <>
      <Box display={{ base: 'none', md: 'flex' }}>
        <Button variant={variant} onClick={onClick}>
          Manage subscription
        </Button>
      </Box>
      <Box display={{ base: 'flex', md: 'none' }}>
        <Button variant={variant} asChild>
          <Link
            href={`${getCustomerPortalPath(organizationSlug)}/subscriptions/${subscriptionId}?${searchParams.toString()}`}
          >
            Manage subscription
          </Link>
        </Button>
      </Box>
    </>
  )
}
