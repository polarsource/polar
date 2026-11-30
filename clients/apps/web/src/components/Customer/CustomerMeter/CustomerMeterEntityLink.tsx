'use client'

import {
  formatQuantity,
  getEventNames,
} from '@/components/Meter/meterDefinition'
import { EntityLink } from '@/components/Shared/EntityLink'
import { type EntityMenuAction } from '@/components/Shared/EntityLinkMenu'
import {
  EntityPreview,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { buildCustomerDashboardPath } from '@/utils/customer'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Plus } from '@polar-sh/orbit/icons'
import { getCustomerLabel } from '../CustomerEntityLink'

const PreviewRow = ({
  label,
  value,
  muted = false,
}: {
  label: string
  value: string
  muted?: boolean
}) => (
  <Box justifyContent="between" gap="m">
    <Text color="muted">{label}</Text>
    <Text tabularNums color={muted ? 'muted' : 'default'}>
      {value}
    </Text>
  </Box>
)

// What a customer meter link shows while it is pointed at: where the
// customer stands on the meter. Everything is at hand, so nothing loads.
const CustomerMeterPreview = ({
  customerMeter,
  meter,
}: {
  customerMeter: schemas['CustomerMeter']
  meter: Pick<schemas['Meter'], 'name'>
}) => (
  <EntityPreview isLoading={false} isError={false}>
    <EntityPreviewSection>
      <EntityPreviewTitle
        title={meter.name}
        aside={
          <Text color="muted">{getCustomerLabel(customerMeter.customer)}</Text>
        }
      />
      <Text color="muted">Customer meter</Text>
    </EntityPreviewSection>
    <EntityPreviewSection divided>
      <PreviewRow
        label="Consumed"
        value={formatQuantity(customerMeter.consumed_units)}
      />
      <PreviewRow
        label="Credited"
        value={formatQuantity(customerMeter.credited_units)}
        muted={customerMeter.credited_units === 0}
      />
      <PreviewRow
        label="Balance"
        value={
          customerMeter.credited_units > 0
            ? formatQuantity(customerMeter.balance)
            : '—'
        }
        muted={customerMeter.credited_units === 0}
      />
    </EntityPreviewSection>
  </EntityPreview>
)

// A customer's usage of a meter as a link to its page: the meter, then whose
// usage it is, with a card about it and a menu.
export const CustomerMeterEntityLink = ({
  organization,
  customerMeter,
  meter,
  onAddCredits,
}: {
  organization: schemas['Organization']
  customerMeter: schemas['CustomerMeter']
  meter: Pick<schemas['Meter'], 'id' | 'name' | 'filter'>
  // Given to members who can credit customers.
  onAddCredits?: () => void
}) => {
  const { customer } = customerMeter
  const eventNames = getEventNames(meter.filter)
  const eventsQuery = new URLSearchParams({
    range: 'last3Months',
    customerIds: customer.id,
    ...(eventNames.length > 0 ? { eventTypes: eventNames.join(',') } : {}),
  })
  const menuItems: EntityMenuAction[] = [
    ...(onAddCredits
      ? [{ label: 'Add credits', icon: <Plus />, onSelect: onAddCredits }]
      : []),
    {
      label: "Customer's events",
      href: `/dashboard/${organization.slug}/analytics/events?${eventsQuery.toString()}`,
    },
    {
      label: 'View customer',
      href: buildCustomerDashboardPath(organization.slug, customer),
    },
    { label: 'Copy customer meter ID', copy: customerMeter.id },
  ]

  return (
    <EntityLink
      kind="customerMeter"
      href={`/dashboard/${organization.slug}/products/meters/${meter.id}/customers/${customer.id}`}
      menuItems={menuItems}
      secondary={getCustomerLabel(customer)}
      preview={
        <CustomerMeterPreview customerMeter={customerMeter} meter={meter} />
      }
    >
      {meter.name}
    </EntityLink>
  )
}
