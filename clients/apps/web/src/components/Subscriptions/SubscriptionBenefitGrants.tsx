'use client'

import { BenefitGrantAction } from '@/components/Benefit/BenefitGrantAction'
import { BenefitGrantStatus } from '@/components/Benefit/BenefitGrantStatus'
import { benefitsDisplayNames } from '@/components/Benefit/utils'
import {
  CondensedTable,
  CondensedTableHeader,
  useCondensedTable,
  type CondensedTableColumn,
} from '@/components/Shared/CondensedTable'
import { useHasPermission } from '@/hooks/permissions'
import { useAllBenefitGrants } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { format } from 'date-fns'
import Link from 'next/link'

type Grant = schemas['BenefitGrant']

const getRowId = (grant: Grant) => grant.id

// What the subscription gives the customer, and whether each grant went
// through.
export const SubscriptionBenefitGrants = ({
  organization,
  subscription,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
}) => {
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )
  // Grants cannot be listed by subscription, so all of the customer's are.
  const { data } = useAllBenefitGrants(organization.id, {
    customer_id: [subscription.customer_id],
    sorting: ['-granted_at'],
  })
  const grants = (data ?? []).filter(
    ({ subscription_id }) => subscription_id === subscription.id,
  )

  const renderBenefit = (grant: Grant) =>
    grant.benefit.is_deleted ? (
      <Text lineClamp={1}>{grant.benefit.description}</Text>
    ) : (
      <Link
        href={`/dashboard/${organization.slug}/products/benefits/${grant.benefit.id}`}
        className="min-w-0 truncate hover:underline"
      >
        <Text lineClamp={1}>{grant.benefit.description}</Text>
      </Link>
    )
  const renderAction = (grant: Grant) =>
    canManageCustomers ? <BenefitGrantAction grant={grant} /> : null

  const columns: CondensedTableColumn<Grant>[] = [
    {
      id: 'benefit',
      header: 'Benefit',
      meta: { grow: 2, minWidth: 120 },
      cell: ({ row: { original: grant } }) => renderBenefit(grant),
    },
    {
      id: 'type',
      header: 'Type',
      meta: { width: 160 },
      cell: ({ row: { original: grant } }) => (
        <Text color="text-secondary" lineClamp={1}>
          {benefitsDisplayNames[grant.benefit.type]}
        </Text>
      ),
    },
    {
      id: 'status',
      header: 'Status',
      meta: { width: 170 },
      cell: ({ row: { original: grant } }) => (
        <BenefitGrantStatus grant={grant} />
      ),
    },
    {
      id: 'granted',
      header: 'Granted',
      meta: { width: 120 },
      cell: ({ row: { original: grant } }) => (
        <Text
          color="text-secondary"
          fontVariantNumeric="tabular-nums"
          textWrap="nowrap"
        >
          {grant.granted_at
            ? format(new Date(grant.granted_at), 'MMM d, yyyy')
            : '—'}
        </Text>
      ),
    },
    {
      id: 'action',
      header: '',
      meta: { width: 88, align: 'end' },
      cell: ({ row: { original: grant } }) => renderAction(grant),
    },
  ]
  const table = useCondensedTable({ columns, rows: grants, getRowId })

  if (grants.length === 0) return null

  return (
    <Box as="section" flexDirection="column" rowGap="l">
      <Heading level={3} size="xxs">
        Benefit grants
      </Heading>
      <Box flexDirection="column" marginHorizontal="-m">
        <CondensedTableHeader table={table} compact />
        <CondensedTable
          table={table}
          renderCompact={(grant) => (
            <>
              <Box alignItems="center" justifyContent="between" gap="l">
                {renderBenefit(grant)}
                {renderAction(grant)}
              </Box>
              <BenefitGrantStatus grant={grant} />
            </>
          )}
        />
      </Box>
    </Box>
  )
}
