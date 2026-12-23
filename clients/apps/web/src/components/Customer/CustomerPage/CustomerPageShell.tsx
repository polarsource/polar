'use client'

import { MasterDetailLayoutContent } from '@/components/Layout/MasterDetailLayout'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type PropsWithChildren, type ReactNode } from 'react'
import { CustomerHeader } from './CustomerHeader'
import { CustomerSubnav } from './CustomerSubnav'

interface CustomerPageShellProps extends PropsWithChildren {
  organization: schemas['Organization']
  customer: schemas['Customer']
  // Controls for this section, across from the tabs.
  aside?: ReactNode
}

export const CustomerPageShell = ({
  organization,
  customer,
  aside,
  children,
}: CustomerPageShellProps) => {
  const name = customer.name || customer.billing_name
  const showBillingName =
    !!customer.name &&
    !!customer.billing_name &&
    customer.name.toLocaleLowerCase() !==
      customer.billing_name.toLocaleLowerCase()

  return (
    <MasterDetailLayoutContent
      header={
        <Box width="100%" alignItems="start" justifyContent="between" gap="l">
          <Box flexDirection="column" rowGap="s" minWidth={0}>
            <Box alignItems="baseline" columnGap="s" minWidth={0}>
              <Text variant="heading-xxs" as="h1" truncate>
                {name || customer.email || '—'}
              </Text>
              {showBillingName && (
                <Text color="muted" truncate>
                  {customer.billing_name}
                </Text>
              )}
            </Box>
            {name && customer.email && (
              <Text color="muted" truncate>
                {customer.email}
              </Text>
            )}
          </Box>

          <CustomerHeader organization={organization} customer={customer} />
        </Box>
      }
    >
      <Box flexDirection="column" rowGap={aside ? 'xl' : '3xl'}>
        <Box
          alignItems="center"
          justifyContent="between"
          flexWrap="wrap"
          columnGap="l"
          rowGap="m"
          minHeight={36}
        >
          <CustomerSubnav organization={organization} customer={customer} />
          {aside}
        </Box>
        {children}
      </Box>
    </MasterDetailLayoutContent>
  )
}
