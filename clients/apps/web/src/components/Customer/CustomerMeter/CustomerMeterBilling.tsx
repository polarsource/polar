'use client'

import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { FileText } from '@polar-sh/orbit/icons'
import { MeterSectionHeader } from '@/components/Meter/MeterSectionHeader'
import { BillingIntervalsTable } from '@/components/Subscriptions/SubscriptionBillingIntervals'
import { useSubscriptionBillingIntervals } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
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
  const { data, isLoading, isError } = useSubscriptionBillingIntervals(
    subscription?.id ?? '',
    { enabled },
  )
  if (!reducerBilling) return null
  if (!subscription) {
    return (
      <Box flexDirection="column" rowGap="m">
        <MeterSectionHeader title="Billing" />
        <CondensedTableEmpty
          icon={FileText}
          title="Not on a plan"
          description={`No active subscription bills this customer for ${meter.name}.`}
        />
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
      ) : isError ? (
        <CondensedTableEmpty icon={FileText} title="Billing failed to load" />
      ) : usages.length === 0 ? (
        <CondensedTableEmpty
          icon={FileText}
          title="Nothing billed yet"
          description="Usage is billed at the end of each period."
        />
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
