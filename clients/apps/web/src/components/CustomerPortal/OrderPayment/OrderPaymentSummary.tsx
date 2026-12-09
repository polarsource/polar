import { isReactivationOrder } from '@/utils/order'
import { type schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { hasCompleteBillingAddress } from '../BillingDetailsFields'
import {
  PortalDivider,
  PortalRow,
  PortalRows,
  PortalText,
} from '../PortalPrimitives'
import { OrderPaymentCard } from './OrderPaymentCard'

export const OrderPaymentSummary = ({
  order,
}: {
  order: schemas['CustomerOrder']
}) => {
  const format = (amount: number) =>
    formatCurrency('compact')(amount, order.currency)
  const isTaxCalculated =
    order.status !== 'draft' || hasCompleteBillingAddress(order.billing_address)
  const caption =
    order.status === 'pending' && !isReactivationOrder(order)
      ? `Overdue since ${new Date(order.created_at).toLocaleDateString('en-US', { dateStyle: 'medium' })}`
      : isTaxCalculated
        ? 'Amount due'
        : 'Amount due, plus tax'

  return (
    <OrderPaymentCard rowGap="2xl">
      <Box flexDirection="column" rowGap="xs">
        <Heading level={1} size="l">
          {format(order.due_amount)}
        </Heading>
        <PortalText tone="secondary">{caption}</PortalText>
      </Box>

      <Box flexDirection="column" rowGap="l">
        <PortalRows>
          {order.items.map((item) => (
            <PortalRow
              key={item.id}
              label={item.label}
              value={format(item.amount)}
              numeric
            />
          ))}
        </PortalRows>
        <PortalDivider />
        <PortalRows>
          <PortalRow
            label="Subtotal"
            value={format(order.subtotal_amount)}
            numeric
          />
          {order.discount_amount > 0 && (
            <PortalRow
              label="Discount"
              value={format(-order.discount_amount)}
              numeric
            />
          )}
          {isTaxCalculated && (
            <PortalRow
              label={
                order.tax_behavior === 'inclusive'
                  ? 'Taxes (included)'
                  : 'Taxes'
              }
              value={format(order.tax_amount)}
              numeric
            />
          )}
          {order.applied_balance_amount !== 0 && (
            <PortalRow
              label="Account balance"
              value={format(order.applied_balance_amount)}
              numeric
            />
          )}
        </PortalRows>
        {isTaxCalculated ? (
          <PortalRow
            label="Total due"
            value={format(order.due_amount)}
            emphasis
            numeric
          />
        ) : (
          <PortalText tone="secondary" className="text-sm">
            Tax is calculated once you enter your billing address.
          </PortalText>
        )}
      </Box>
    </OrderPaymentCard>
  )
}
