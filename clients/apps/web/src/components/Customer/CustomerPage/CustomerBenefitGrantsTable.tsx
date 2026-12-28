'use client'

import { BenefitGrantActionMenu } from '@/components/Benefit/BenefitGrantAction'
import { BenefitGrantStatus } from '@/components/Benefit/BenefitGrantStatus'
import { benefitsDisplayNames } from '@/components/Benefit/utils'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import {
  type CondensedTableColumn,
  CondensedTableEmpty,
} from '@/components/Shared/CondensedTable'
import { EntityLink } from '@/components/Shared/EntityLink'
import {
  AMOUNT,
  DATE,
  LIMIT,
  SectionTable,
  STATUS,
} from '@/components/Shared/SectionTable'
import { useHasPermission } from '@/hooks/permissions'
import { useBenefitGrants } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Gift } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import { GrantBenefitModal } from './GrantBenefitModal'

type Grant = schemas['BenefitGrant']

interface CustomerBenefitGrantsTableProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

const BenefitCell = ({
  organization,
  grant,
}: {
  organization: schemas['Organization']
  grant: Grant
}) => {
  if (grant.benefit.is_deleted) {
    return <Text truncate>{grant.benefit.description}</Text>
  }
  const licenseKeyId =
    grant.benefit.type === 'license_keys' &&
    'license_key_id' in grant.properties
      ? grant.properties.license_key_id
      : undefined
  const href = `/dashboard/${organization.slug}/products/benefits/${grant.benefit.id}`
  return (
    <EntityLink
      kind="benefit"
      secondary={benefitsDisplayNames[grant.benefit.type]}
      href={licenseKeyId ? `${href}?license_key_id=${licenseKeyId}` : href}
    >
      {grant.benefit.description}
    </EntityLink>
  )
}

export const CustomerBenefitGrantsTable = ({
  organization,
  customer,
}: CustomerBenefitGrantsTableProps) => {
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = useBenefitGrants(
    customer.organization_id,
    {
      customer_id: [customer.id],
      page,
      limit: LIMIT,
      sorting: ['-granted_at'],
    },
  )

  const columns: CondensedTableColumn<Grant>[] = [
    {
      id: 'benefit',
      header: 'Benefit',
      meta: { grow: 2, minWidth: 150, skeleton: [180, 140] },
      cell: ({ row }) => (
        <BenefitCell organization={organization} grant={row.original} />
      ),
    },
    ...(customer.type === 'team'
      ? [
          {
            id: 'member',
            header: 'Member',
            meta: { grow: 1, minWidth: 80, skeleton: [96] },
            cell: ({ row: { original: grant } }) => (
              <Text
                truncate
                color={grant.member ? undefined : 'muted'}
                title={grant.member?.email}
              >
                {grant.member ? grant.member.name || grant.member.email : '—'}
              </Text>
            ),
          } satisfies CondensedTableColumn<Grant>,
        ]
      : []),
    {
      id: 'status',
      header: 'Status',
      meta: { ...STATUS, width: 156, skeleton: [64] },
      cell: ({ row }) => <BenefitGrantStatus grant={row.original} />,
    },
    {
      id: 'date',
      header: 'Date',
      meta: { ...DATE, skeleton: [88] },
      cell: ({ row: { original: grant } }) => {
        const date =
          grant.manually_revoked_at ?? grant.revoked_at ?? grant.granted_at
        return date ? (
          <EventTimestamp timestamp={date} focusable={false} />
        ) : (
          <Text color="muted">—</Text>
        )
      },
    },
    {
      id: 'actions',
      header: '',
      meta: AMOUNT,
      cell: ({ row }) =>
        canManageCustomers && <BenefitGrantActionMenu grant={row.original} />,
    },
  ]

  return (
    <SectionTable
      title="Benefits"
      aside={canManageCustomers && <GrantBenefitModal customer={customer} />}
      columns={columns}
      rows={data?.items ?? []}
      getRowId={(grant) => grant.id}
      isLoading={isLoading}
      pagination={{
        page,
        totalPages: data?.pagination.max_page ?? page,
        onPageChange: setPage,
      }}
      empty={
        isError ? (
          <CondensedTableEmpty icon={Gift} title="Benefits failed to load" />
        ) : (
          <CondensedTableEmpty
            icon={Gift}
            title="No benefits yet"
            description="They come with products, or you can grant one yourself."
          />
        )
      }
    />
  )
}
