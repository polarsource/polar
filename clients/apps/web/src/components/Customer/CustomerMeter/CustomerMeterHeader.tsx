'use client'

import { getCustomerLabel } from '@/components/Customer/CustomerEntityLink'
import { getEventsExplorerHref } from '@/components/Meter/meterDefinition'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { BillingPeriodEntityLink } from '@/components/Subscriptions/BillingPeriodEntityLink'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { useToast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { buildCustomerDashboardPath } from '@/utils/customer'
import { schemas } from '@polar-sh/client'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  ChevronRight,
  CircleUserRound,
  Copy,
  Plus,
  ShortText,
} from '@polar-sh/orbit/icons'
import Link from 'next/link'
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

  return (
    <Box
      alignItems="start"
      justifyContent="between"
      gap="l"
      paddingTop="2xl"
      paddingBottom="xl"
    >
      <Box flexDirection="column" rowGap="s" minWidth={0}>
        <Box alignItems="center" gap="s" minWidth={0}>
          <Link
            href={`/dashboard/${organization.slug}/products/meters/${meter.id}`}
            className="min-w-0"
          >
            <Heading level={6} size="xxs" color="text-secondary" lineClamp={1}>
              {meter.name}
            </Heading>
          </Link>
          <Box color="text-tertiary" flexShrink={0}>
            <ChevronRight className="size-4" />
          </Box>
          <Heading level={1} size="xxs" lineClamp={1}>
            {getCustomerLabel(customer)}
          </Heading>
        </Box>
        <Box alignItems="center" columnGap="l" rowGap="xs" flexWrap="wrap">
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
                  <Text color="text-secondary">
                    Resets {formatDay(period.end)}
                  </Text>
                </>
              )}
            </>
          ) : isLoading ? null : (
            <Text color="text-secondary">No metered plan</Text>
          )}
        </Box>
      </Box>
      <ToolbarActionsMenu groups={actions} />
    </Box>
  )
}
