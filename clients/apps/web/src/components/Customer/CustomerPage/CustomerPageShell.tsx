'use client'

import {
  DashboardHeader,
  DashboardPageContent,
} from '@/components/Layout/DashboardHeader'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { PropsWithChildren } from 'react'
import { CustomerHeader } from './CustomerHeader'
import { CustomerSubnav } from './CustomerSubnav'

interface CustomerPageShellProps extends PropsWithChildren {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

export const CustomerPageShell = ({
  organization,
  customer,
  children,
}: CustomerPageShellProps) => {
  const hasName = (customer.name?.length ?? 0) > 0
  const showBillingName =
    hasName &&
    !!customer.billing_name &&
    customer.name?.toLocaleLowerCase() !==
      customer.billing_name.toLocaleLowerCase()

  return (
    <Box flexDirection="column" width="100%" paddingBottom="3xl">
      <DashboardHeader
        parents={[
          {
            label: 'Customers',
            href: `/dashboard/${organization.slug}/customers`,
          },
        ]}
        title={
          <Text as="h1" truncate>
            {hasName ? customer.name : (customer.billing_name ?? '—')}
            {showBillingName && (
              <Text as="span" color="muted">
                {' '}
                {customer.billing_name}
              </Text>
            )}
          </Text>
        }
        accessory={
          <CustomerSubnav organization={organization} customer={customer} />
        }
        actions={
          <CustomerHeader organization={organization} customer={customer} />
        }
      />
      <DashboardPageContent>
        <Box flexDirection="column" paddingTop="2xl">
          {children}
        </Box>
      </DashboardPageContent>
    </Box>
  )
}
