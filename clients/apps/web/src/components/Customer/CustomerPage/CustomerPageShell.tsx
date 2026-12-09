'use client'

import { MasterDetailLayoutContent } from '@/components/Layout/MasterDetailLayout'
import { schemas } from '@polar-sh/client'
import { Text, Heading } from '@polar-sh/orbit'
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
    <MasterDetailLayoutContent
      header={
        <>
          <Box flexDirection="column">
            <Heading level={1} size="xs">
              {hasName ? customer.name : (customer.billing_name ?? '—')}
              {showBillingName && (
                <Text
                  as="span"
                  fontSize={3}
                  textWrap="pretty"
                  color="text-secondary"
                >
                  {' '}
                  {customer.billing_name}
                </Text>
              )}
            </Heading>
            {(customer.email || customer.type === 'individual') && (
              <Heading level={6} color="text-secondary">
                {customer.email ?? '—'}
              </Heading>
            )}
          </Box>

          <CustomerHeader organization={organization} customer={customer} />
        </>
      }
    >
      <Box flexDirection="column" rowGap="3xl">
        <CustomerSubnav organization={organization} customer={customer} />
        {children}
      </Box>
    </MasterDetailLayoutContent>
  )
}
