'use client'

import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { CopyButton } from '@/components/Events/CopyButton'
import { Field } from '@/components/Events/EventDetailField'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { formatQuantity } from '@/components/Meter/meterDefinition'
import { PanelSection } from '@/components/Meter/PanelSection'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { BillingPeriodEntityLink } from '@/components/Subscriptions/BillingPeriodEntityLink'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { type CustomerMeterState } from './useCustomerMeterState'

// A customer's standing on a meter at a glance, in the panel beside its page.
export const CustomerMeterProperties = ({
  organization,
  customer,
  meter,
  state: { customerMeter, subscription, period },
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
  meter: schemas['Meter']
  state: CustomerMeterState
}) => {
  const credited = customerMeter?.credited_units ?? 0
  return (
    <Box flexDirection="column">
      <Box
        alignItems="center"
        justifyContent="between"
        paddingLeft="l"
        paddingRight="m"
        paddingTop="m"
      >
        <Text>Details</Text>
        {customerMeter && (
          <CopyButton value={customerMeter.id} label="Copy customer meter ID" />
        )}
      </Box>
      <Box flexDirection="column" paddingHorizontal="l" paddingVertical="m">
        <Field label="Customer">
          <CustomerEntityLink organization={organization} customer={customer} />
        </Field>
        <Field label="Meter">
          <Link
            href={`/dashboard/${organization.slug}/products/meters/${meter.id}`}
            className="block min-w-0"
          >
            <Text truncate>{meter.name}</Text>
          </Link>
        </Field>
        <Field label="Plan">
          {subscription ? (
            <ProductEntityLink
              organization={organization}
              product={subscription.product}
            />
          ) : (
            <Text color="muted">None</Text>
          )}
        </Field>
        <Field label="Period">
          {period ? (
            <BillingPeriodEntityLink
              organization={organization}
              meter={meter}
              start={period.start.toISOString()}
              end={period.end.toISOString()}
              customerId={customer.id}
            />
          ) : (
            <Text color="muted">All time</Text>
          )}
        </Field>
      </Box>
      <PanelSection title="Balance">
        <Box flexDirection="column">
          <Field label="Consumed">
            <Text tabularNums>
              {formatQuantity(customerMeter?.consumed_units ?? 0)}
            </Text>
          </Field>
          <Field label="Credited">
            <Text tabularNums color={credited ? 'default' : 'muted'}>
              {formatQuantity(credited)}
            </Text>
          </Field>
          <Field label="Balance">
            {credited > 0 && customerMeter ? (
              <Text
                tabularNums
                color={customerMeter.balance < 0 ? 'danger' : 'default'}
              >
                {formatQuantity(customerMeter.balance)}
              </Text>
            ) : (
              <Text color="muted">—</Text>
            )}
          </Field>
          {customerMeter && (
            <Field label="Updated">
              <EventTimestamp
                timestamp={
                  customerMeter.modified_at ?? customerMeter.created_at
                }
                format="relative"
              />
            </Field>
          )}
        </Box>
      </PanelSection>
    </Box>
  )
}
