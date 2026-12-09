'use client'

import {
  formatQuantity,
  getEventsExplorerHref,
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
    <Text color="text-secondary">{label}</Text>
    <Text
      fontVariantNumeric="tabular-nums"
      color={muted ? 'text-secondary' : 'text-primary'}
    >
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
          <Text as="span" color="text-secondary">
            {getCustomerLabel(customerMeter.customer)}
          </Text>
        }
      />
      <Text color="text-secondary">Customer meter</Text>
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
  hideCustomer = false,
}: {
  organization: schemas['Organization']
  customerMeter: schemas['CustomerMeter']
  meter: Pick<schemas['Meter'], 'id' | 'name' | 'filter'>
  // Given to members who can credit customers.
  onAddCredits?: () => void
  // Leaves out whose usage it is, where the page already says.
  hideCustomer?: boolean
}) => {
  const { customer } = customerMeter
  const menuItems: EntityMenuAction[] = [
    ...(onAddCredits
      ? [{ label: 'Add credits', icon: <Plus />, onSelect: onAddCredits }]
      : []),
    {
      label: "Customer's events",
      href: getEventsExplorerHref(organization.slug, meter.id, customer.id),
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
      secondary={hideCustomer ? undefined : getCustomerLabel(customer)}
      preview={
        <CustomerMeterPreview customerMeter={customerMeter} meter={meter} />
      }
    >
      {meter.name}
    </EntityLink>
  )
}
