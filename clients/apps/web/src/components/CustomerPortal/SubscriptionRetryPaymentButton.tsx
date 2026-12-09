'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { useCustomerPortalContext } from './CustomerPortalProvider'
import { useCustomerOrders } from '@/hooks/queries/customerPortal'
import { canRetryOrderPayment } from '@/utils/order'
import { Client, schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'

export const SubscriptionRetryPaymentButton = ({
  api,
  subscription,
}: {
  api: Client
  subscription: schemas['CustomerSubscription']
}) => {
  const { organizationSlug } = useCustomerPortalContext()
  const searchParams = useSearchParams()
  const { data: orders } = useCustomerOrders(api, {
    subscription_id: subscription.id,
    status: ['pending'],
    limit: 1,
    // Overdue renewals are paid oldest first
    sorting: ['created_at'],
  })
  const retryableOrder = orders?.items.find(canRetryOrderPayment)

  if (!retryableOrder) {
    return null
  }

  return (
    <Link
      href={`${getCustomerPortalPath(organizationSlug)}/orders/${retryableOrder.id}/pay?${searchParams.toString()}`}
    >
      <Button>Retry payment</Button>
    </Link>
  )
}
