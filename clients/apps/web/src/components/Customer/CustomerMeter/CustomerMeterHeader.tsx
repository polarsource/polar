'use client'

import {
  DashboardHeader,
  DashboardPageContent,
} from '@/components/Layout/DashboardHeader'
import { getCustomerLabel } from '@/components/Customer/CustomerEntityLink'
import { getEventsExplorerHref } from '@/components/Meter/meterDefinition'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { BillingPeriodEntityLink } from '@/components/Subscriptions/BillingPeriodEntityLink'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { useToast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { buildCustomerDashboardPath } from '@/utils/customer'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CircleUserRound, Copy, Plus, ShortText } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { type CustomerMeterState } from './useCustomerMeterState'

const formatDay = (date: Date) =>
  date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })

export const CustomerMeterHeader = ({
  organization,
  customer,
  meter,
  state: { customerMeter, subscription, period, isLoading },
  onAddCredits,
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
  meter: schemas['Meter']
  state: CustomerMeterState
  onAddCredits?: () => void
}) => {
  const router = useRouter()
  const { toast } = useToast()
  const safeCopy = useSafeCopy(toast)

  const actions = [
    onAddCredits
      ? [
          {
            key: 'credit',
            label: 'Add credits',
            icon: <Plus />,
            onSelect: onAddCredits,
          },
        ]
      : [],
    [
      {
        key: 'customer',
        label: 'View customer',
        icon: <CircleUserRound />,
        onSelect: () =>
          router.push(buildCustomerDashboardPath(organization.slug, customer)),
      },
      {
        key: 'events',
        label: "Customer's events",
        icon: <ShortText />,
        onSelect: () =>
          router.push(
            getEventsExplorerHref(organization.slug, meter.id, customer.id),
          ),
      },
    ],
    customerMeter
      ? [
          {
            key: 'copy',
            label: 'Copy customer meter ID',
            icon: <Copy />,
            onSelect: () =>
              safeCopy(customerMeter.id).then(() =>
                toast({ title: 'Customer meter ID copied' }),
              ),
          },
        ]
      : [],
  ]

  const metersPath = `/dashboard/${organization.slug}/products/meters`

  return (
    <>
      <DashboardHeader
        parents={[
          { label: 'Meters', href: metersPath },
          { label: meter.name, href: `${metersPath}/${meter.id}` },
        ]}
        title={getCustomerLabel(customer)}
        actions={<ToolbarActionsMenu groups={actions} />}
      />
      <DashboardPageContent>
        <Box
          alignItems="center"
          columnGap="l"
          rowGap="xs"
          flexWrap="wrap"
          paddingTop="l"
        >
          {subscription ? (
            <>
              <ProductEntityLink
                organization={organization}
                product={subscription.product}
              />
              {period && (
                <>
                  <BillingPeriodEntityLink
                    organization={organization}
                    meter={meter}
                    start={period.start.toISOString()}
                    end={period.end.toISOString()}
                    customerId={customer.id}
                  />
                  <Text color="muted">Resets {formatDay(period.end)}</Text>
                </>
              )}
            </>
          ) : isLoading ? null : (
            <Text color="muted">No metered plan</Text>
          )}
        </Box>
      </DashboardPageContent>
    </>
  )
}
