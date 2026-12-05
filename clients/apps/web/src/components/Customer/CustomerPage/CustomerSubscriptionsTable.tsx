'use client'

import { AddSubscriptionButton } from '@/components/Customer/AddSubscription/AddSubscriptionButton'
import { CatalogVersionLabel } from '@/components/Products/CatalogVersionLabel'
import AmountLabel from '@/components/Shared/AmountLabel'
import { SubscriptionStatusLabel } from '@/components/Subscriptions/utils'
import { useSubscriptions } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Button, DataTable, Text, Truncated } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'

interface CustomerSubscriptionsTableProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

export const CustomerSubscriptionsTable = ({
  organization,
  customer,
}: CustomerSubscriptionsTableProps) => {
  const { data: subscriptions, isLoading } = useSubscriptions(
    customer.organization_id,
    {
      customer_id: customer.id,
      limit: 999,
      sorting: ['-started_at'],
    },
  )

  const hasNoSubscription =
    subscriptions !== undefined &&
    subscriptions.items.every(({ ended_at }) => ended_at !== null)

  return (
    <Box flexDirection="column" rowGap="l">
      <Box alignItems="center" justifyContent="between" columnGap="m">
        <Text variant="heading-xxs" as="h3">
          Subscriptions
        </Text>
        {hasNoSubscription && (
          <AddSubscriptionButton
            organization={organization}
            customer={customer}
          />
        )}
      </Box>
      <DataTable
        data={subscriptions?.items ?? []}
        columns={[
          {
            header: 'Product Name',
            accessorKey: 'product.name',
            cell: ({ row: { original } }) => (
              <Box alignItems="center" columnGap="s" minWidth={0}>
                <Truncated>
                  <Text as="span">{original.product.name}</Text>
                </Truncated>
                <CatalogVersionLabel
                  organization={organization}
                  version={original.product}
                />
              </Box>
            ),
          },
          {
            header: 'Status',
            accessorKey: 'status',
            cell: ({ row: { original } }) => (
              <SubscriptionStatusLabel
                className="text-xs"
                subscription={original}
              />
            ),
          },
          {
            header: 'Amount',
            accessorKey: 'amount',
            cell: ({ row: { original } }) =>
              original.amount && original.currency ? (
                <AmountLabel
                  amount={original.amount}
                  currency={original.currency}
                  interval={original.recurring_interval}
                  intervalCount={original.recurring_interval_count}
                />
              ) : (
                <span>—</span>
              ),
          },
          {
            header: '',
            accessorKey: 'action',
            cell: ({ row: { original } }) => (
              <Box justifyContent="end">
                <Link
                  href={`/dashboard/${organization.slug}/sales/subscriptions/${original.id}`}
                >
                  <Button variant="secondary" size="sm">
                    View
                  </Button>
                </Link>
              </Box>
            ),
          },
        ]}
        isLoading={isLoading}
        className="text-sm"
      />
    </Box>
  )
}
