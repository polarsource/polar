import { EmptyState } from '@/components/Shared/EmptyState'
import type { InboxFilters } from '@/hooks/queries/notifications'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Bell, Check } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { CATEGORY_LABELS } from './filterOptions'

export const NotificationListEmpty = ({
  filters: { status, category },
  organizationName,
  settingsHref,
  onViewAll,
  onNavigate,
}: {
  filters: InboxFilters
  organizationName?: string
  settingsHref: string | undefined
  onViewAll?: () => void
  onNavigate?: () => void
}) => {
  const subject = category ? `${category} notifications` : 'notifications'

  if (status === 'unread') {
    return (
      <EmptyState
        bordered={false}
        icon={<Check aria-hidden="true" />}
        title="You're all caught up"
        description={
          organizationName
            ? `No unread ${subject} for ${organizationName}.`
            : `No unread ${subject}.`
        }
        actions={
          onViewAll && [
            {
              text: 'View all',
              children: 'View all',
              variant: 'ghost',
              size: 'sm',
              onClick: onViewAll,
            },
          ]
        }
      />
    )
  }

  return (
    <Box flexDirection="column" alignItems="center" paddingBottom="xl">
      <EmptyState
        bordered={false}
        icon={<Bell aria-hidden="true" />}
        title={`No ${subject} yet`}
        description={`${category ? CATEGORY_LABELS[category] : 'Sales and account'} alerts show up here.`}
      />
      {settingsHref && (
        <Link href={settingsHref} className="underline" onClick={onNavigate}>
          <Text as="span">Notification settings</Text>
        </Link>
      )}
    </Box>
  )
}
