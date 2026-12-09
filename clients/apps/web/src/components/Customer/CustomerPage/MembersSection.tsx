'use client'

import { requireOrganizationSlug } from '@/utils/organizationIdentity'
import { useModal } from '@/components/Modal/useModal'
import { useCopyMemberLoginLink } from '@/hooks/useCopyMemberLoginLink'
import { useMembers } from '@/hooks/queries/members'
import { useMultipleCustomerSeats } from '@/hooks/queries/seats'
import { MoreVertOutlined } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import {
  Avatar,
  Button,
  DataTable,
  InlineModal,
  Status,
  type StatusColor,
  Text,
  Truncated,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import { useMemo, useState } from 'react'
import { EditMemberModal } from '../EditMemberModal'
import { seatStatusDisplayConfig } from '../../Seats/seatStatus'

const roleDisplayConfig: Record<
  'owner' | 'billing_manager' | 'member',
  [string, StatusColor]
> = {
  owner: ['Owner', 'blue'],
  billing_manager: ['Billing Manager', 'purple'],
  member: ['Member', 'gray'],
}

// Which status to surface when a member holds multiple seats (highest first).
const seatStatusPriority: schemas['SeatStatus'][] = [
  'pending',
  'claimed',
  'revoked',
]

interface MembersSectionProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
  subscriptions?: schemas['Subscription'][]
  orders?: schemas['Order'][]
}

export const MembersSection = ({
  organization,
  customer,
  subscriptions,
  orders,
}: MembersSectionProps) => {
  const { data: membersData, isLoading } = useMembers(customer.id)
  const copyMemberLoginLink = useCopyMemberLoginLink(organization.slug)

  const isEnabled = customer.type === 'team'

  // Filters out non-seat subscriptions and orders to minimize no. requests.
  // Could in future be replaced with an endpoint
  const seatContainers = useMemo(
    () =>
      isEnabled
        ? [
            ...(subscriptions ?? [])
              .filter((subscription) => typeof subscription.seats === 'number')
              .map((subscription) => ({ subscriptionId: subscription.id })),
            ...(orders ?? [])
              .filter((order) => typeof order.seats === 'number')
              .map((order) => ({ orderId: order.id })),
          ]
        : [],
    [isEnabled, subscriptions, orders],
  )
  const { seats } = useMultipleCustomerSeats(seatContainers)

  const [selectedMember, setSelectedMember] = useState<
    schemas['Member'] | null
  >(null)
  const {
    show: showEditMemberModal,
    hide: hideEditMemberModal,
    isShown: isEditMemberModalShown,
  } = useModal()

  const members = useMemo(
    () => membersData?.pages.flatMap((page) => page.items) ?? [],
    [membersData],
  )

  const seatsByMemberId = useMemo(() => {
    const map = new Map<string, schemas['CustomerSeat'][]>()
    seats.forEach((seat) => {
      if (!seat.member_id) {
        return
      }
      const existing = map.get(seat.member_id) ?? []
      existing.push(seat)
      map.set(seat.member_id, existing)
    })
    return map
  }, [seats])

  if (!isEnabled) {
    return null
  }

  return (
    <Box flexDirection="column" gap="l">
      <Text variant="heading-xxs" as="h3">
        Members
      </Text>
      <DataTable
        data={members}
        columns={[
          {
            header: 'Member',
            accessorKey: 'email',
            size: 260,
            cell: ({ row: { original } }) => (
              <Box alignItems="center" gap="m" minWidth={0}>
                <Avatar
                  className="h-8 w-8"
                  name={original.name ?? original.email}
                  avatar_url={null}
                />
                <Box flexDirection="column" minWidth={0}>
                  <Truncated>
                    <Text as="span">{original.name ?? original.email}</Text>
                  </Truncated>
                  {original.name && (
                    <Truncated>
                      <Text as="span" color="muted">
                        {original.email}
                      </Text>
                    </Truncated>
                  )}
                </Box>
              </Box>
            ),
          },
          {
            header: 'Role',
            accessorKey: 'role',
            cell: ({ row: { original } }) => {
              const [label, color] = roleDisplayConfig[original.role]
              return <Status color={color} status={label} size="small" />
            },
          },
          {
            header: 'Seat',
            id: 'seat',
            cell: ({ row: { original } }) => {
              const memberSeats = seatsByMemberId.get(original.id) ?? []
              const status = seatStatusPriority.find((candidate) =>
                memberSeats.some((seat) => seat.status === candidate),
              )
              const config = status
                ? seatStatusDisplayConfig[status]
                : undefined
              if (!config) {
                return <Text>—</Text>
              }
              const [label, color] = config
              return (
                <Box alignItems="center" gap="s">
                  <Status color={color} status={label} size="small" />
                  {memberSeats.length > 1 && (
                    <Text variant="caption" color="muted">
                      {memberSeats.length} seats
                    </Text>
                  )}
                </Box>
              )
            },
          },
          {
            header: 'External ID',
            accessorKey: 'external_id',
            cell: ({ row: { original } }) => (
              <Truncated>
                <Text>{original.external_id ?? '—'}</Text>
              </Truncated>
            ),
          },
          {
            header: 'Created',
            accessorKey: 'created_at',
            cell: ({ row: { original } }) => (
              <FormattedDateTime datetime={original.created_at} />
            ),
          },
          {
            id: 'actions',
            header: () => null,
            size: 60,
            cell: ({ row: { original } }) => (
              <Box justifyContent="end" onClick={(e) => e.stopPropagation()}>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button className="h-8 w-8" variant="ghost" size="icon">
                      <MoreVertOutlined fontSize="inherit" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem
                      onClick={() => {
                        setSelectedMember(original)
                        showEditMemberModal()
                      }}
                    >
                      Edit member
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      disabled={!organization.slug}
                      onClick={() => copyMemberLoginLink(original.email)}
                    >
                      Copy login link
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </Box>
            ),
          },
        ]}
        isLoading={isLoading}
        className="text-sm"
      />
      <InlineModal
        isShown={isEditMemberModalShown}
        hide={hideEditMemberModal}
        modalContent={
          selectedMember ? (
            <EditMemberModal
              member={selectedMember}
              customerId={customer.id}
              seats={seatsByMemberId.get(selectedMember.id) ?? []}
              organizationId={organization.id}
              organizationSlug={requireOrganizationSlug(organization.slug)}
              customerType={customer.type}
              onClose={hideEditMemberModal}
            />
          ) : null
        }
      />
    </Box>
  )
}
