import {
  useInboxNotifications,
  type InboxFilter,
} from '@/hooks/queries/notifications'
import { EmptyState } from '@/components/Shared/EmptyState'
import { useAuth } from '@/hooks/auth'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Bell, Check } from '@polar-sh/orbit/icons'
import { PopoverClose } from '@polar-sh/ui/components/ui/popover'
import Link from 'next/link'
import { NotificationRow } from './NotificationRow'

export const NotificationList = ({
  filter,
  onViewAll,
  settingsHref,
}: {
  filter: InboxFilter
  onViewAll: () => void
  settingsHref: string | undefined
}) => {
  const { userOrganizations } = useAuth()
  const {
    data,
    isError,
    refetch,
    hasNextPage,
    fetchNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
  } = useInboxNotifications(filter)

  if (!data) {
    return isError ? (
      <Alert
        variant="danger"
        title="Couldn't load notifications."
        description="Check your connection and try again."
        actions={[{ text: 'Retry', onClick: () => refetch() }]}
      />
    ) : (
      <Box
        flexDirection="column"
        role="status"
        aria-busy="true"
        aria-label="Loading notifications"
      >
        {Array.from({ length: 4 }, (_, index) => (
          <Box key={index} flexDirection="column" padding="m" rowGap="xs">
            <Text loading placeholderText="A notification title goes here" />
            <Text
              variant="caption"
              loading
              placeholderText="A shorter subtitle"
            />
          </Box>
        ))}
      </Box>
    )
  }

  const notifications = data.pages.flatMap((page) => page.items)

  if (notifications.length === 0 && !hasNextPage) {
    return filter === 'unread' ? (
      <EmptyState
        bordered={false}
        icon={<Check aria-hidden="true" />}
        title="You're all caught up"
        description="No unread notifications."
        actions={[
          {
            text: 'View all',
            children: 'View all',
            variant: 'ghost',
            size: 'sm',
            onClick: onViewAll,
          },
        ]}
      />
    ) : (
      <Box flexDirection="column" alignItems="center" paddingBottom="xl">
        <EmptyState
          bordered={false}
          icon={<Bell aria-hidden="true" />}
          title="No notifications yet"
          description="Sales and account alerts show up here."
        />
        {settingsHref && (
          <PopoverClose asChild>
            <Link href={settingsHref} className="underline">
              <Text as="span">Notification settings</Text>
            </Link>
          </PopoverClose>
        )}
      </Box>
    )
  }

  return (
    <>
      <Box as="ul" flexDirection="column">
        {notifications.map((notification) => (
          <NotificationRow
            key={notification.id}
            notification={notification}
            showOrganization={userOrganizations.length > 1}
          />
        ))}
      </Box>
      {hasNextPage && (
        <Box justifyContent="center" padding="s">
          <Button
            variant="ghost"
            size="sm"
            loading={isFetchingNextPage}
            onClick={() => fetchNextPage()}
          >
            {isFetchNextPageError
              ? "Couldn't load more. Try again"
              : 'Load more'}
          </Button>
        </Box>
      )}
    </>
  )
}
