import {
  useInboxNotifications,
  type InboxFilters,
  type InboxNotification,
} from '@/hooks/queries/notifications'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect } from 'react'
import { groupByDay } from './groupByDay'
import { NotificationListEmpty } from './NotificationListEmpty'
import { NotificationRow } from './NotificationRow'

export const NotificationList = ({
  filters,
  variant,
  showOrganization,
  organizationName,
  settingsHref,
  onViewAll,
  onNavigate,
}: {
  filters: InboxFilters
  variant: 'popover' | 'page'
  showOrganization: boolean
  organizationName?: string
  settingsHref: string | undefined
  onViewAll?: () => void
  onNavigate?: () => void
}) => {
  const {
    data,
    dataUpdatedAt,
    isError,
    refetch,
    hasNextPage,
    fetchNextPage,
    isFetching,
    isFetchingNextPage,
    isFetchNextPageError,
  } = useInboxNotifications(filters)
  const notifications = data?.pages.flatMap((page) => page.items) ?? []
  const isEmpty = notifications.length === 0
  const isRefilling = !!data && isEmpty && hasNextPage && !isFetchNextPageError

  useEffect(() => {
    if (isRefilling && !isFetching) {
      fetchNextPage()
    }
  }, [isRefilling, isFetching, fetchNextPage])

  if (!data && isError) {
    return (
      <Alert
        variant="danger"
        title="Couldn't load notifications."
        description="Check your connection and try again."
        actions={[{ text: 'Retry', onClick: () => refetch() }]}
      />
    )
  }

  if (!data || isRefilling) {
    return (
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

  if (isEmpty && !hasNextPage) {
    return (
      <NotificationListEmpty
        filters={filters}
        organizationName={organizationName}
        settingsHref={settingsHref}
        onViewAll={onViewAll}
        onNavigate={onNavigate}
      />
    )
  }

  const renderRows = (items: InboxNotification[]) => (
    <Box as="ul" flexDirection="column">
      {items.map((notification) => (
        <NotificationRow
          key={notification.id}
          notification={notification}
          showOrganization={showOrganization}
          onNavigate={onNavigate}
        />
      ))}
    </Box>
  )

  return (
    <Box flexDirection="column" rowGap="l">
      {variant === 'popover'
        ? renderRows(notifications)
        : groupByDay(notifications, new Date(dataUpdatedAt)).map(
            ({ day, items }) => (
              <Box as="section" key={day} flexDirection="column" rowGap="xs">
                <Box
                  paddingHorizontal="s"
                  paddingBottom="s"
                  borderBottomWidth={1}
                  borderStyle="solid"
                  borderColor="border-primary"
                >
                  <Text variant="caption" color="muted" as="h2">
                    {day}
                  </Text>
                </Box>
                {renderRows(items)}
              </Box>
            ),
          )}
      {hasNextPage && (variant === 'page' || isEmpty) && (
        <Box justifyContent="center">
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
    </Box>
  )
}
