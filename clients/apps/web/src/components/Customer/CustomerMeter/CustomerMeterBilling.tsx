'use client'

import { MeterSectionHeader } from '@/components/Meter/MeterSectionHeader'
import { BillingIntervalsTable } from '@/components/Subscriptions/SubscriptionBillingIntervals'
import { useSubscriptionBillingIntervals } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

// What the customer's usage on the meter was billed at, period by period,
// for organizations billing from the reducers.
export const CustomerMeterBilling = ({
  organization,
  meter,
  subscription,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  subscription: schemas['Subscription'] | null
}) => {
  const reducerBilling =
    !!organization.feature_settings?.reducer_billing_enabled
  const enabled = reducerBilling && !!subscription
  const { data, isLoading } = useSubscriptionBillingIntervals(
    subscription?.id ?? '',
    { enabled },
  )
  if (!reducerBilling) return null
  if (!subscription) {
    return (
      <Box flexDirection="column" rowGap="m">
        <MeterSectionHeader title="Billing" />
        <Box paddingHorizontal="m" paddingVertical="l">
          <Text color="muted">
            No active subscription bills this customer for {meter.name}.
          </Text>
        </Box>
      </Box>
    )
  }
  const usages = (data ?? []).filter(
    (usage) => usage.interval.meter.id === meter.id,
  )

  return (
    <Box flexDirection="column" rowGap="m">
      <MeterSectionHeader
        title="Billing"
        viewAll={{
          href: `/dashboard/${organization.slug}/sales/subscriptions/${subscription.id}`,
          label: 'View subscription',
        }}
      />
      {isLoading ? (
        <div className="animate-pulse">
          <Box
            height={120}
            borderRadius="m"
            backgroundColor="background-card"
          />
        </div>
      ) : usages.length === 0 ? (
        <Box paddingHorizontal="m" paddingVertical="l">
          <Text color="muted">Nothing billed on this meter yet.</Text>
        </Box>
      ) : (
        <BillingIntervalsTable
          organization={organization}
          usages={usages}
          customerId={subscription.customer.id}
          bleed={false}
        />
      )}
    </Box>
  )
}
