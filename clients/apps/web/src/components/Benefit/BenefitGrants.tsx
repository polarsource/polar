import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { DATE, SectionTable, STATUS } from '@/components/Shared/SectionTable'
import {
  type CondensedTableColumn,
  CondensedTableEmpty,
} from '@/components/Shared/CondensedTable'
import { EntityLink } from '@/components/Shared/EntityLink'
import { useHasPermission } from '@/hooks/permissions'
import { useGrantsForBenefit } from '@/hooks/queries/benefits'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Gift } from '@polar-sh/orbit/icons'
import { parseAsStringLiteral, useQueryStates } from 'nuqs'
import { type ReactNode } from 'react'
import { BenefitGrantActionMenu } from './BenefitGrantAction'
import { BenefitGrantStatus } from './BenefitGrantStatus'
import BenefitGrantStatusSelect, {
  BenefitGrantStatusFilter,
} from './BenefitGrantStatusSelect'
import { type BenefitProps } from './BenefitProperties'

type Grant = schemas['BenefitGrant']

const filterParsers = {
  grant_status: parseAsStringLiteral<BenefitGrantStatusFilter>([
    'any',
    'granted',
    'revoked',
  ]).withDefault('any'),
}

const SlackChannel = ({ grant }: { grant: Grant }) => {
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
    <Box minWidth={0} flexDirection="column">
      <Text monospace truncate>
        {properties.channel_name ? `#${properties.channel_name}` : '—'}
      </Text>
      {properties.invite_url ? (
        <a
          href={properties.invite_url}
          target="_blank"
          rel="noopener noreferrer"
          className="hover:underline"
        >
          <Text variant="caption" color="muted">
            {status}, open invite
          </Text>
        </a>
      ) : (
        <Text variant="caption" color="muted" truncate>
          {status}
        </Text>
      )}
    </Box>
  )
}

export const BenefitGrants = ({
  organization,
  benefit,
  titleSlot,
}: BenefitProps & { titleSlot?: ReactNode }) => {
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )
  const { pagination, setPagination, resetPage } = useDataTableQueryState({
    urlKeyPrefix: 'grants',
  })
  const [{ grant_status: grantStatus }, setFilters] =
    useQueryStates(filterParsers)
  const { data, isLoading, isError } = useGrantsForBenefit({
    benefitId: benefit.id,
    organizationId: organization.id,
    page: pagination.pageIndex + 1,
    limit: pagination.pageSize,
    // `is_granted=false` matches pending and errored grants as well as revoked
    // ones, so "Revoked" can include a few of those.
    ...(grantStatus !== 'any' ? { isGranted: grantStatus === 'granted' } : {}),
  })
  const rows = data?.items ?? []
  const base = `/dashboard/${organization.slug}/sales`

  const columns: CondensedTableColumn<Grant>[] = [
    {
      id: 'customer',
      header: 'Customer',
      meta: { grow: 2, minWidth: 140, skeleton: [140, 110, 160] },
      cell: ({ row }) => (
        <CustomerEntityLink
          organization={organization}
          customer={row.original.customer}
        />
      ),
    },
    ...(rows.some((grant) => grant.member)
      ? [
          {
            id: 'member',
            header: 'Member',
            meta: { grow: 1, minWidth: 100, skeleton: [96, 120] },
            cell: ({ row: { original: grant } }) => (
              <Text truncate color={grant.member ? undefined : 'muted'}>
                {grant.member ? grant.member.name || grant.member.email : '—'}
              </Text>
            ),
          } satisfies CondensedTableColumn<Grant>,
        ]
      : []),
    {
      id: 'status',
      header: 'Status',
      meta: { ...STATUS, skeleton: [64, 88] },
      cell: ({ row }) => <BenefitGrantStatus grant={row.original} />,
    },
    ...(benefit.type === 'slack_shared_channel'
      ? [
          {
            id: 'slack',
            header: 'Slack',
            meta: { grow: 1, minWidth: 120, skeleton: [96, 120] },
            cell: ({ row }) => <SlackChannel grant={row.original} />,
          } satisfies CondensedTableColumn<Grant>,
        ]
      : []),
    {
      id: 'source',
      header: 'Source',
      meta: { grow: 1, minWidth: 110, skeleton: [88, 96] },
      cell: ({ row: { original: grant } }) =>
        grant.subscription_id ? (
          <EntityLink
            kind="subscription"
            href={`${base}/subscriptions/${grant.subscription_id}`}
          >
            Subscription
          </EntityLink>
        ) : grant.order_id ? (
          <EntityLink kind="order" href={`${base}/${grant.order_id}`}>
            Order
          </EntityLink>
        ) : (
          <Text color="muted">
            {grant.manually_granted_at ? 'Manual' : '—'}
          </Text>
        ),
    },
    {
      id: 'date',
      header: 'Created',
      meta: { ...DATE, skeleton: [88] },
      cell: ({ row }) => (
        <EventTimestamp timestamp={row.original.created_at} focusable={false} />
      ),
    },
    ...(canManageCustomers
      ? [
          {
            id: 'actions',
            header: '',
            meta: { width: 32, align: 'end' as const },
            cell: ({ row }) => <BenefitGrantActionMenu grant={row.original} />,
          } satisfies CondensedTableColumn<Grant>,
        ]
      : []),
  ]

  return (
    <SectionTable
      title="Grants"
      titleSlot={titleSlot}
      aside={
        <Box width="auto">
          <BenefitGrantStatusSelect
            statuses={['granted', 'revoked']}
            value={grantStatus}
            onChange={(status) => {
              setFilters({ grant_status: status })
              resetPage()
            }}
          />
        </Box>
      }
      columns={columns}
      rows={rows}
      getRowId={(grant) => grant.id}
      isLoading={isLoading}
      pagination={{
        page: pagination.pageIndex + 1,
        totalPages: data?.pagination.max_page ?? 1,
        onPageChange: (page) =>
          setPagination({ ...pagination, pageIndex: page - 1 }),
      }}
      empty={
        isError ? (
          <CondensedTableEmpty icon={Gift} title="Grants failed to load" />
        ) : grantStatus === 'any' ? (
          <CondensedTableEmpty
            icon={Gift}
            title="No grants yet"
            description="Grants show up once a customer gets this benefit."
          />
        ) : (
          <CondensedTableEmpty icon={Gift} title="No grants match" />
        )
      }
    />
  )
}
