'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { useCustomerPortalContext } from './CustomerPortalProvider'
import { toast } from '@/components/Toast/use-toast'
import {
  useCustomerPortalCustomer,
  useCustomerReactivationOrder,
} from '@/hooks/queries/customerPortal'
import { Client, schemas } from '@polar-sh/client'
import { Alert, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { ReactNode } from 'react'
import { hasCompleteBillingAddress } from './BillingDetailsFields'

const useMissingBillingDetails = (
  subscription: schemas['CustomerSubscription'],
) => {
  const { data: customer } = useCustomerPortalCustomer()

  return {
    paymentMethod:
      !!customer &&
      !subscription.payment_method_id &&
      !customer.default_payment_method_id,
    billingAddress:
      !!customer && !hasCompleteBillingAddress(customer.billing_address),
  }
}

const describeMissingDetails = (
  missing: ReturnType<typeof useMissingBillingDetails>,
) =>
  [
    missing.paymentMethod && 'a payment method',
    missing.billingAddress && 'a billing address',
  ]
    .filter(Boolean)
    .join(' and ')

export const TrialBillingDetailsAlert = ({
  subscription,
}: {
  subscription: schemas['CustomerSubscription']
}) => {
  const missing = useMissingBillingDetails(subscription)

  if (!missing.paymentMethod && !missing.billingAddress) {
    return null
  }

  return (
    <Alert
      variant="warning"
      title="Add your billing details"
      description={`Add ${describeMissingDetails(missing)} to keep your subscription after the trial ends.`}
    />
  )
}

export const TrialSubscriptionActions = ({
  subscription,
  canChangePlan,
  onChangePlan,
  children,
}: {
  subscription: schemas['CustomerSubscription']
  canChangePlan: boolean
  onChangePlan: () => void
  children?: ReactNode
}) => {
  const { organizationSlug } = useCustomerPortalContext()
  const searchParams = useSearchParams()
  const missing = useMissingBillingDetails(subscription)
  const isMissingBillingDetails =
    missing.paymentMethod || missing.billingAddress

  return (
    <>
      {canChangePlan && (
        <Button onClick={onChangePlan} variant="secondary">
          Change plan
        </Button>
      )}

      {children}

      {isMissingBillingDetails && (
        <Box>
          <Link
            href={`${getCustomerPortalPath(organizationSlug)}/settings?${searchParams.toString()}`}
          >
            <Button>Add billing details</Button>
          </Link>
        </Box>
      )}
    </>
  )
}

export const TrialEndedAlert = () => (
  <Alert
    variant="warning"
    title="Your trial has ended"
    description="Reactivate to keep your subscription."
  />
)

export const TrialEndedSubscriptionActions = ({
  api,
  subscription,
}: {
  api: Client
  subscription: schemas['CustomerSubscription']
}) => {
  const router = useRouter()
  const { organizationSlug } = useCustomerPortalContext()
  const searchParams = useSearchParams()
  const reactivationOrder = useCustomerReactivationOrder(api)

  const onReactivate = async () => {
    try {
      const order = await reactivationOrder.mutateAsync(subscription.id)
      router.push(
        `${getCustomerPortalPath(organizationSlug)}/orders/${order.id}/pay?${searchParams.toString()}`,
      )
    } catch {
      toast({
        title: 'Could not reactivate subscription',
        description: 'Try again in a moment.',
      })
    }
  }

  return (
    <Button
      onClick={onReactivate}
      loading={reactivationOrder.isPending || reactivationOrder.isSuccess}
    >
      Reactivate subscription
    </Button>
  )
}
