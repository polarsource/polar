import { useOptionalDashboardOrganization } from '@/hooks/dashboardOrganization'
import { useAuth } from '@/hooks/auth'
import {
  INBOX_UNREAD_COUNT_MAX,
  useInboxUnreadCount,
  useMarkInboxRead,
  type InboxFilters,
} from '@/hooks/queries/notifications'
import { Button, SegmentedControl, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Bell, Settings2 } from '@polar-sh/orbit/icons'
import { useSidebar } from '@polar-sh/ui/components/atoms/Sidebar'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@polar-sh/ui/components/ui/popover'
import Link from 'next/link'
import { useState } from 'react'
import { STATUS_OPTIONS } from './filterOptions'
import { NotificationList } from './NotificationList'

export const NotificationsPopover = () => {
  const [open, setOpen] = useState(false)
  const { isMobile, setOpenMobile } = useSidebar()
  const organization = useOptionalDashboardOrganization()
  const { data: unreadCount = 0 } = useInboxUnreadCount()
  const unreadLabel =
    unreadCount >= INBOX_UNREAD_COUNT_MAX
      ? `${INBOX_UNREAD_COUNT_MAX - 1}+`
      : `${unreadCount}`
  const bellProps = {
    className: 'relative size-8! p-0',
    variant: 'ghost',
    children: (
      <>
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
      </>
    ),
  } as const
  const bellLabel =
    unreadCount > 0 ? `Notifications, ${unreadLabel} unread` : 'Notifications'

  return (
    <>
      <span className="sr-only" aria-live="polite">
        {unreadCount > 0 && `${unreadLabel} unread notifications`}
      </span>
      {isMobile && organization ? (
        <Link
          href={`/dashboard/${organization.slug}/notifications?status=unread&organization_id=all`}
          aria-label={bellLabel}
          onClick={() => setOpenMobile(false)}
        >
          <Button asChild {...bellProps} />
        </Link>
      ) : (
        <Popover modal open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <Button aria-label={bellLabel} {...bellProps} />
          </PopoverTrigger>
          <PopoverContent
            sideOffset={8}
            collisionPadding={8}
            align="start"
            aria-label="Notifications"
            className="w-[400px] max-w-[calc(100vw-16px)] overflow-hidden rounded-2xl p-0"
          >
            <NotificationsPanel
              hasUnread={unreadCount > 0}
              dashboardHref={organization && `/dashboard/${organization.slug}`}
              onNavigate={() => setOpen(false)}
            />
          </PopoverContent>
        </Popover>
      )}
    </>
  )
}

const NotificationsPanel = ({
  hasUnread,
  dashboardHref,
  onNavigate,
}: {
  hasUnread: boolean
  dashboardHref: string | undefined
  onNavigate: () => void
}) => {
  const [status, setStatus] = useState<InboxFilters['status']>('unread')
  const { userOrganizations } = useAuth()
  const markAllRead = useMarkInboxRead()
  const settingsHref =
    dashboardHref && `${dashboardHref}/settings/notifications`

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
          options={STATUS_OPTIONS}
          value={status}
          onChange={setStatus}
        />
        {settingsHref && (
          <Link
            href={settingsHref}
            aria-label="Notification settings"
            onClick={onNavigate}
          >
            <Box
              padding="s"
              borderRadius="full"
              backgroundColor={{ hover: 'background-card' }}
            >
              <Settings2 size={16} aria-hidden="true" />
            </Box>
          </Link>
        )}
      </Box>
      <Box flexDirection="column" minHeight={0} overflowY="auto" padding="s">
        <NotificationList
          filters={{ status }}
          variant="popover"
          showOrganization={userOrganizations.length > 1}
          settingsHref={settingsHref}
          onNavigate={onNavigate}
        />
      </Box>
      {(hasUnread || dashboardHref) && (
        <Box
          alignItems="center"
          paddingHorizontal="s"
          paddingVertical="xs"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
        >
          {hasUnread && (
            <Button
              variant="ghost"
              size="sm"
              loading={markAllRead.isPending}
              onClick={() => markAllRead.mutate(undefined)}
            >
              Mark all as read
            </Button>
          )}
          {dashboardHref && (
            <Box marginLeft="auto">
              <Link
                href={`${dashboardHref}/notifications?organization_id=all`}
                onClick={onNavigate}
              >
                <Button variant="ghost" size="sm" asChild>
                  View all
                </Button>
              </Link>
            </Box>
          )}
        </Box>
      )}
    </Box>
  )
}
