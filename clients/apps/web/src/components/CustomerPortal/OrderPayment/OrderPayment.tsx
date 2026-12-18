'use client'

import {
  useCustomerPaymentMethods,
  useCustomerPortalCustomer,
} from '@/hooks/queries/customerPortal'
import { loadPolarStripe } from '@/utils/stripe'
import { type Client, type schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { getThemePreset } from '@polar-sh/ui/hooks/theming'
import { Elements } from '@stripe/react-stripe-js'
import { useTheme } from 'next-themes'
import Link from 'next/link'
import { useState } from 'react'
import { PortalText } from '../PortalPrimitives'
import { OrderPaymentCard } from './OrderPaymentCard'
import { OrderPaymentForm } from './OrderPaymentForm'
import { OrderPaymentSummary } from './OrderPaymentSummary'
import { useHandleOrderPaid } from './useHandleOrderPaid'

export const OrderPayment = ({
  api,
  order: initialOrder,
  doneHref,
}: {
  api: Client
  order: schemas['CustomerOrder']
  doneHref: string
}) => {
  const theme = useTheme()
  const themingPreset = getThemePreset(theme.resolvedTheme as 'light' | 'dark')
  const [stripePromise] = useState(() => loadPolarStripe())
  const [order, setOrder] = useState(initialOrder)

  const { data: customer } = useCustomerPortalCustomer()
  const { data: paymentMethods, isPending: paymentMethodsPending } =
    useCustomerPaymentMethods(api)

  const handleSucceeded = useHandleOrderPaid(initialOrder, doneHref)

  if (order.status !== 'draft' && order.status !== 'pending') {
    return (
      <OrderPaymentCard alignItems="center" textAlign="center" rowGap="xs">
        <Box as="span" color="text-primary">
          Nothing to pay
        </Box>
        <PortalText tone="secondary" className="text-sm">
          This order doesn&apos;t need to be paid.
        </PortalText>
        <Box marginTop="l">
          <Link href={doneHref}>
            <Button variant="secondary">Back to customer portal</Button>
          </Link>
        </Box>
      </OrderPaymentCard>
    )
  }

  const savedPaymentMethods = (paymentMethods?.items ?? []).filter((pm) =>
    order.payment_method_types.includes(pm.type),
  )

  return (
    <Box flexDirection="column" rowGap="xl">
      <OrderPaymentSummary order={order} />
      {customer && !paymentMethodsPending && (
        <Elements
          // Allowed types depend on the billing country, and Elements can't update them in place
          key={order.payment_method_types.join(',')}
          stripe={stripePromise}
          options={{
            locale: 'en',
            ...(order.is_payment_required
              ? { mode: 'subscription', amount: order.due_amount }
              : { mode: 'setup' }),
            currency: order.currency,
            setupFutureUsage: 'off_session',
            allowedPaymentMethodTypes: order.payment_method_types,
            paymentMethodCreation: 'manual',
            appearance: themingPreset.stripe,
          }}
        >
          <OrderPaymentForm
            api={api}
            order={order}
            customer={customer}
            savedPaymentMethods={savedPaymentMethods}
            onOrderUpdated={setOrder}
            onSucceeded={handleSucceeded}
          />
        </Elements>
      )}
    </Box>
  )
}
