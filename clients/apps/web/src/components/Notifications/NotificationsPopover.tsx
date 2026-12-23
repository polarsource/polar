import { useOptionalDashboardOrganization } from '@/hooks/dashboardOrganization'
import {
  INBOX_UNREAD_COUNT_MAX,
  useInboxUnreadCount,
  useMarkInboxRead,
  type InboxFilter,
} from '@/hooks/queries/notifications'
import { Button, SegmentedControl, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Bell, Settings2 } from '@polar-sh/orbit/icons'
import {
  Popover,
  PopoverClose,
  PopoverContent,
  PopoverTrigger,
} from '@polar-sh/ui/components/ui/popover'
import Link from 'next/link'
import { useState } from 'react'
import { NotificationList } from './NotificationList'

const FILTERS: { value: InboxFilter; label: string }[] = [
  { value: 'unread', label: 'Unread' },
  { value: 'all', label: 'All' },
]

export const NotificationsPopover = () => {
  const { data: unreadCount = 0 } = useInboxUnreadCount()
  const unreadLabel =
    unreadCount >= INBOX_UNREAD_COUNT_MAX
      ? `${INBOX_UNREAD_COUNT_MAX - 1}+`
      : `${unreadCount}`

  return (
    <Popover modal>
      <PopoverTrigger asChild>
        <Button
          className="relative size-8! p-0"
          variant="ghost"
          aria-label={
            unreadCount > 0
              ? `Notifications, ${unreadLabel} unread`
              : 'Notifications'
          }
        >
          <Bell size={16} aria-hidden="true" />
          {unreadCount > 0 && (
            <Box
              as="span"
              display="flex"
              position="absolute"
              top={-2}
              left="l"
              height={16}
              minWidth={16}
              alignItems="center"
              justifyContent="center"
              paddingHorizontal="xs"
              borderRadius="full"
              backgroundColor="background-inverse"
            >
              <Text
                as="span"
                variant="label"
                leading="none"
                color="inverse"
                tabularNums
              >
                {unreadLabel}
              </Text>
            </Box>
          )}
        </Button>
      </PopoverTrigger>
      <span className="sr-only" aria-live="polite">
        {unreadCount > 0 && `${unreadLabel} unread notifications`}
      </span>
      <PopoverContent
        sideOffset={8}
        collisionPadding={8}
        align="start"
        aria-label="Notifications"
        className="w-[400px] max-w-[calc(100vw-16px)] overflow-hidden rounded-2xl p-0"
      >
        <NotificationsPanel hasUnread={unreadCount > 0} />
      </PopoverContent>
    </Popover>
  )
}

const NotificationsPanel = ({ hasUnread }: { hasUnread: boolean }) => {
  const [filter, setFilter] = useState<InboxFilter>('unread')
  const organization = useOptionalDashboardOrganization()
  const markAllRead = useMarkInboxRead()
  const settingsHref =
    organization && `/dashboard/${organization.slug}/settings/notifications`

  return (
    <Box flexDirection="column" maxHeight={560}>
      <Box
        alignItems="center"
        columnGap="s"
        paddingHorizontal="l"
        paddingVertical="s"
        borderBottomWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Box flex={1}>
          <Text variant="title" as="h2">
            Notifications
          </Text>
        </Box>
        <SegmentedControl
          size="sm"
          options={FILTERS}
          value={filter}
          onChange={setFilter}
        />
        {settingsHref && (
          <PopoverClose asChild>
            <Link href={settingsHref} aria-label="Notification settings">
              <Box
                padding="s"
                borderRadius="full"
                backgroundColor={{ hover: 'background-card' }}
              >
                <Settings2 size={16} aria-hidden="true" />
              </Box>
            </Link>
          </PopoverClose>
        )}
      </Box>
      <Box flexDirection="column" minHeight={0} overflowY="auto" padding="s">
        <NotificationList
          filter={filter}
          onViewAll={() => setFilter('all')}
          settingsHref={settingsHref}
        />
      </Box>
      {hasUnread && (
        <Box
          paddingHorizontal="s"
          paddingVertical="xs"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
        >
          <Button
            variant="ghost"
            size="sm"
            loading={markAllRead.isPending}
            onClick={() => markAllRead.mutate()}
          >
            Mark all as read
          </Button>
        </Box>
      )}
    </Box>
  )
}
