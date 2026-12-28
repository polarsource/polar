import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'
import { DisputeCustomerContextCard } from './DisputeCustomerContextCard'
import { DisputeOrderContextCard } from './DisputeOrderContextCard'

export const DisputeContextView = ({
  organization,
  order,
  children,
}: {
  organization: schemas['Organization']
  order: schemas['Order']
  children?: ReactNode
}) => (
  <Box flexDirection="column" rowGap="s">
    {children}
    <DisputeOrderContextCard organization={organization} order={order} />
    <DisputeCustomerContextCard
      organization={organization}
      customer={order.customer}
    />
  </Box>
)
