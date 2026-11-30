'use client'

import { AddCreditsModal } from '@/components/Customer/AddCredits/AddCreditsModal'
import { CustomerMeterBilling } from '@/components/Customer/CustomerMeter/CustomerMeterBilling'
import { CustomerMeterCredits } from '@/components/Customer/CustomerMeter/CustomerMeterCredits'
import { CustomerMeterHeader } from '@/components/Customer/CustomerMeter/CustomerMeterHeader'
import { CustomerMeterProperties } from '@/components/Customer/CustomerMeter/CustomerMeterProperties'
import {
  type CustomerMeterState,
  useCustomerMeterState,
} from '@/components/Customer/CustomerMeter/useCustomerMeterState'
import { formatQuantity } from '@/components/Meter/meterDefinition'
import { MeterRecentEvents } from '@/components/Meter/MeterRecentEvents'
import { MeterUsageChart } from '@/components/Meter/MeterUsageChart'
import { estimateMeteredCost } from '@/components/Products/ProductForm/Pricing/utils'
import { useHasPermission } from '@/hooks/permissions'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'

// Where the period stands: credits used up so far, or what usage costs.
const PeriodSummary = ({
  state: { customerMeter, unitPrice },
}: {
  state: CustomerMeterState
}) => {
  const used = customerMeter?.consumed_units ?? 0
  const credited = customerMeter?.credited_units ?? 0
  if (credited > 0) {
    const left = credited - used
    return (
      <Box flexDirection="column" rowGap="xs" width={240}>
        <div className="dark:bg-polar-700 h-1 overflow-hidden rounded-full bg-gray-200">
          <div
            className={`h-full rounded-full ${left < 0 ? 'bg-red-500' : 'bg-blue-500'}`}
            style={{ width: `${Math.min(100, (used / credited) * 100)}%` }}
          />
        </div>
        <Text
          variant="caption"
          color={left < 0 ? 'danger' : 'muted'}
          tabularNums
        >
          {left >= 0
            ? `${formatQuantity(left)} of ${formatQuantity(credited)} credits left`
            : `${formatQuantity(-left)} over ${formatQuantity(credited)} credits`}
        </Text>
      </Box>
    )
  }
  if (unitPrice) {
    return (
      <Text variant="caption" color="muted" tabularNums>
        {formatCurrency('compact')(
          estimateMeteredCost(unitPrice, used),
          unitPrice.price_currency,
        )}{' '}
        so far this period
      </Text>
    )
  }
  return (
    <Text variant="caption" color="muted">
      This period
    </Text>
  )
}

export default function CustomerMeterPage({
  organization,
  customer,
  meter,
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
  meter: schemas['Meter']
}) {
  const state = useCustomerMeterState(organization, customer, meter)
  const canCredit = useHasPermission(organization.id, 'customers:manage')
  const [creditOpen, setCreditOpen] = useState(false)
  const onAddCredits = canCredit ? () => setCreditOpen(true) : undefined

  return (
    <Box flexDirection="column" width="100%" paddingBottom="3xl">
      <CustomerMeterHeader
        organization={organization}
        customer={customer}
        meter={meter}
        state={state}
        onAddCredits={onAddCredits}
      />
      <Box flexDirection="column" rowGap="3xl" paddingTop="l">
        {!state.isLoading && (
          <MeterUsageChart
            meter={meter}
            customerId={customer.id}
            period={state.period}
            periodSummary={<PeriodSummary state={state} />}
          />
        )}
        <CustomerMeterBilling
          organization={organization}
          meter={meter}
          subscription={state.subscription}
        />
        <CustomerMeterCredits
          organization={organization}
          customer={customer}
          meter={meter}
          periodStart={state.period?.start ?? null}
          onAddCredits={onAddCredits}
        />
        <MeterRecentEvents
          organization={organization}
          meter={meter}
          customerId={customer.id}
        />
        {/* Wide screens show these in a panel of their own beside the page. */}
        <div className="2xl:hidden">
          <Box
            flexDirection="column"
            borderRadius="l"
            borderWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <CustomerMeterProperties
              organization={organization}
              customer={customer}
              meter={meter}
              state={state}
            />
          </Box>
        </div>
      </Box>
      {creditOpen && (
        <InlineModal
          isShown
          hide={() => setCreditOpen(false)}
          modalContent={
            <AddCreditsModal
              organization={organization}
              customer={customer}
              meterId={meter.id}
              onClose={() => setCreditOpen(false)}
            />
          }
        />
      )}
    </Box>
  )
}
