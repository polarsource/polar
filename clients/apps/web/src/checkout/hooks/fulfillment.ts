'use client'

import type { schemas } from '@polar-sh/client'
import { useCallback, useState } from 'react'

import { getPublicServerURL } from '@/utils/api'
import { createSSEListener } from '@/utils/sse'

export const useCheckoutFulfillmentListener = (
  checkout: schemas['CheckoutPublic'],
  maxWaitingTimeMs: number = 15000,
): [() => Promise<void>, string | null] => {
  const [fulfillmentLabel, setFulfillmentLabel] = useState<string | null>(null)

  const fulfillmentListener = useCallback(async () => {
    return await new Promise<void>((resolve, reject) => {
      const url = getPublicServerURL(
        `/v1/checkouts/client/${checkout.client_secret}/stream`,
      )
      const [checkoutEvents, listen] = createSSEListener(url)
      const controller = listen()

      let checkoutSuccessful = false
      let orderCreated = false
      let webhookEventDelivered = false

      const checkResolution = () => {
        if (checkoutSuccessful && orderCreated) {
          setFulfillmentLabel(
            `Waiting confirmation from ${checkout.organization.display_name} `,
          )
        }
        if (checkoutSuccessful && orderCreated && webhookEventDelivered) {
          controller.abort()
          resolve()
        }
      }

      const checkoutUpdatedListener = (data: {
        status: schemas['CheckoutStatus']
      }) => {
        if (data.status === 'succeeded') {
          checkoutSuccessful = true
          setFulfillmentLabel('Payment successful! Processing order...')
          checkoutEvents.off('checkout.updated', checkoutUpdatedListener)
          checkResolution()
        }
      }
      checkoutEvents.on('checkout.updated', checkoutUpdatedListener)

      const orderCreatedListener = () => {
        orderCreated = true
        checkoutEvents.off('checkout.order_created', orderCreatedListener)
        checkResolution()
      }
      checkoutEvents.on('checkout.order_created', orderCreatedListener)

      const webhookEventDeliveredListener = (data: {
        status: schemas['CheckoutStatus']
      }) => {
        if (data.status === 'succeeded') {
          webhookEventDelivered = true
          checkoutEvents.off(
            'checkout.webhook_event_delivered',
            webhookEventDeliveredListener,
          )
          checkResolution()
        }
      }
      checkoutEvents.on(
        'checkout.webhook_event_delivered',
        webhookEventDeliveredListener,
      )

      // Set a timeout to abort the listener if it takes too long
      setTimeout(() => {
        controller.abort()
        reject()
      }, maxWaitingTimeMs)
    })
  }, [checkout, maxWaitingTimeMs])

  return [fulfillmentListener, fulfillmentLabel]
}
