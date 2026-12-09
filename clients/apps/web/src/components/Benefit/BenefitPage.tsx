import { OrderSection } from '@/components/Orders/OrderSection'
import { useHasPermission } from '@/hooks/permissions'
import { useGrantsForBenefit } from '@/hooks/queries/benefits'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { getAPIParams } from '@/utils/datatable'
import { schemas } from '@polar-sh/client'
import { Avatar } from '@polar-sh/orbit'
import { Button } from '@polar-sh/orbit'
import { DataTable, DataTableColumnDef } from '@polar-sh/orbit'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { ExternalLink } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { parseAsStringLiteral, useQueryStates } from 'nuqs'
import { useMemo } from 'react'
import { BenefitGrantAction } from './BenefitGrantAction'
import { BenefitGrantMemberBadge } from './BenefitGrantMemberBadge'
import { BenefitGrantStatus } from './BenefitGrantStatus'
import BenefitGrantStatusSelect, {
  BenefitGrantStatusFilter,
} from './BenefitGrantStatusSelect'

const filterParsers = {
  grant_status: parseAsStringLiteral<BenefitGrantStatusFilter>([
    'any',
    'granted',
    'revoked',
  ]).withDefault('any'),
}

export interface BenefitPageProps {
  benefit: schemas['Benefit']
  organization: schemas['Organization']
}

export const BenefitPage = ({ benefit, organization }: BenefitPageProps) => {
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )
  const { pagination, setPagination, sorting, setSorting, resetPage } =
    useDataTableQueryState()

  const [{ grant_status: grantStatus }, setFilters] =
    useQueryStates(filterParsers)

  const { data: benefitGrants, isLoading } = useGrantsForBenefit({
    benefitId: benefit.id,
    organizationId: organization.id,
    ...getAPIParams(pagination, sorting),
    // The backend only exposes an `is_granted` boolean filter. `is_granted=false`
    // actually matches all non-granted rows — revoked, pending, and errored — so
    // the "Revoked" option may include pending/errored grants in rare cases.
    ...(grantStatus !== 'any' ? { isGranted: grantStatus === 'granted' } : {}),
  })

  const setGrantStatus = (status: BenefitGrantStatusFilter) => {
    setFilters({ grant_status: status })
    resetPage()
  }

  const columns: DataTableColumnDef<schemas['BenefitGrant']>[] = useMemo(() => {
    const cols: DataTableColumnDef<schemas['BenefitGrant']>[] = [
      {
        accessorKey: 'customer',
        header: 'Customer',
        cell: ({ row: { original: grant } }) => (
          <Link
            href={`/dashboard/${organization.slug}/customers/${grant.customer.id}`}
          >
            <Box alignItems="center" gap="m">
              <Avatar
                className="h-10 w-10"
                avatar_url={grant.customer.avatar_url}
                name={grant.customer.email ?? grant.customer.name ?? '—'}
              />
              <Box minWidth={0} flexDirection="column">
                <Text lineClamp={1}>{grant.customer.name ?? '—'}</Text>
                {(grant.customer.email ||
                  grant.customer.type === 'individual') && (
                  <Text
                    fontSize={1}
                    lineHeight="snug"
                    color="text-secondary"
                    lineClamp={1}
                  >
                    {grant.customer.email ?? '—'}
                  </Text>
                )}
              </Box>
            </Box>
          </Link>
        ),
      },
    ]

    cols.push({
      accessorKey: 'member',
      header: 'Member',
      cell: ({ row: { original: grant } }) => (
        <BenefitGrantMemberBadge member={grant.member} />
      ),
    })

    cols.push(
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row: { original: grant } }) => (
          <BenefitGrantStatus grant={grant} />
        ),
      },
      ...(benefit.type === 'slack_shared_channel'
        ? [
            {
              id: 'slack_channel',
              header: 'Slack',
              cell: ({ row: { original: grant } }) => (
                <SlackGrantDetails grant={grant} />
              ),
            } satisfies DataTableColumnDef<schemas['BenefitGrant']>,
          ]
        : []),
      {
        accessorKey: 'created_at',
        header: 'Created',
        cell: ({ row: { original: grant } }) => (
          <FormattedDateTime datetime={grant.created_at} />
        ),
      },
      {
        accessorKey: 'order',
        header: 'Order',
        cell: ({ row: { original: grant } }) => {
          const hasOrder = grant.order_id
          const hasSubscription = grant.subscription_id

          if (!hasOrder && !hasSubscription) {
            return null
          }

          return (
            <Box gap="s">
              {hasOrder && (
                <Link
                  href={`/dashboard/${organization.slug}/sales/${grant.order_id}`}
                >
                  <Button size="sm" variant="secondary">
                    View Order
                  </Button>
                </Link>
              )}
              {hasSubscription && (
                <Link
                  href={`/dashboard/${organization.slug}/sales/subscriptions/${grant.subscription_id}`}
                >
                  <Button size="sm" variant="secondary">
                    View Subscription
                  </Button>
                </Link>
              )}
            </Box>
          )
        },
      },
    )

    if (canManageCustomers) {
      cols.push({
        id: 'actions',
        header: '',
        cell: ({ row: { original: grant } }) => (
          <Box justifyContent="end">
            <BenefitGrantAction grant={grant} />
          </Box>
        ),
      })
    }

    return cols
  }, [benefit.type, canManageCustomers, organization.slug])

  return (
    <OrderSection
      title="Benefit Grants"
      action={
        <Box width="auto">
          <BenefitGrantStatusSelect
            statuses={['granted', 'revoked']}
            value={grantStatus}
            onChange={setGrantStatus}
          />
        </Box>
      }
    >
      <DataTable
        data={benefitGrants?.items || []}
        isLoading={isLoading}
        sorting={sorting}
        onSortingChange={setSorting}
        pagination={pagination}
        rowCount={benefitGrants?.pagination.total_count ?? 0}
        pageCount={benefitGrants?.pagination.max_page ?? 1}
        onPaginationChange={setPagination}
        columns={columns}
      />
    </OrderSection>
  )
}

const SlackGrantDetails = ({ grant }: { grant: schemas['BenefitGrant'] }) => {
  const properties =
    grant.properties as schemas['BenefitGrantSlackSharedChannelProperties']
  const status = properties.connected_team_id
    ? 'Connected'
    : properties.invite_url
      ? 'Invite pending'
      : properties.invited_email
        ? 'Provisioning'
        : 'Waiting for email'

  return (
    <Box minWidth={0} flexDirection="column" gap="s">
      <Box minWidth={0} flexDirection="column">
        <Text fontFamily="mono" lineClamp={1}>
          {properties.channel_name ? `#${properties.channel_name}` : '—'}
        </Text>
        <Text
          fontSize={1}
          lineHeight="snug"
          color="text-secondary"
          lineClamp={1}
        >
          {status}
          {properties.invited_email ? ` · ${properties.invited_email}` : ''}
        </Text>
      </Box>
      {properties.invite_url && (
        <a
          href={properties.invite_url}
          target="_blank"
          rel="noopener noreferrer"
          className="self-start"
        >
          <Button size="sm" variant="secondary">
            <ExternalLink className="h-3 w-3" />
            Open invite
          </Button>
        </a>
      )}
    </Box>
  )
}
