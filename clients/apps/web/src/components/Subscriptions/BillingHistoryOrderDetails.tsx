'use client'

import {
  CondensedTableExpanderCell,
  CondensedTableLine,
} from '@/components/Shared/CondensedTable'
import { OrderEntityLink } from '@/components/Orders/OrderEntityLink'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { BillingHistoryAttempts } from './BillingHistoryAttempts'

// What an order in the billing history opens to: everything that happened on
// it, then the link to its page.
export const BillingHistoryOrderDetails = ({
  organization,
  order,
}: {
  organization: schemas['Organization']
  order: schemas['Order']
}) => (
  <>
    <BillingHistoryAttempts organizationId={organization.id} order={order} />
    <CondensedTableLine inset="m" desktopOnly={false} borderless>
      <CondensedTableExpanderCell />
      <Box flexGrow={1} minWidth={0} alignItems="center">
        <OrderEntityLink
          organization={organization}
          orderId={order.id}
          order={order}
        />
      </Box>
    </CondensedTableLine>
  </>
)
