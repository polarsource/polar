'use client'

import { loadPolarStripe } from '@/utils/stripe'
import { type Client, type schemas } from '@polar-sh/client'
import { Alert, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useEffect } from 'react'
import {
  ConfirmingPaymentAlert,
  UnconfirmedPaymentAlert,
} from './OrderPaymentAlerts'
import { OrderPaymentSummary } from './OrderPaymentSummary'
import { useHandleOrderPaid } from './useHandleOrderPaid'
import { useOrderPayment } from './useOrderPayment'

export const OrderPaymentConfirmation = ({
  api,
  order,
  clientSecret,
  doneHref,
  retryHref,
}: {
  api: Client
  order: schemas['CustomerOrder']
  clientSecret: string
  doneHref: string
  retryHref: string
}) => {
  const handleSucceeded = useHandleOrderPaid(order, doneHref)
  const { state, confirmRedirect } = useOrderPayment({
    api,
    orderId: order.id,
    onSucceeded: handleSucceeded,
  })

  useEffect(() => {
    loadPolarStripe()
      .catch(() => null)
      .then((stripe) => confirmRedirect(stripe, clientSecret))
  }, [confirmRedirect, clientSecret])

  return (
    <Box flexDirection="column" rowGap="xl">
      <OrderPaymentSummary order={order} />
      {state.status === 'failed' ? (
        <>
          <Alert
            variant="danger"
            surface="primary"
            title="Payment failed"
            description={state.error}
          />
          <Link href={retryHref}>
            <Button size="lg" fullWidth>
              Try again
            </Button>
          </Link>
        </>
      ) : state.status === 'unconfirmed' ? (
        <>
          <UnconfirmedPaymentAlert />
          <Link href={doneHref}>
            <Button size="lg" variant="secondary" fullWidth>
              Back to customer portal
            </Button>
          </Link>
        </>
      ) : (
        <ConfirmingPaymentAlert />
      )}
    </Box>
  )
}
