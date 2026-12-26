'use client'

import { DashboardBody } from '@/components/Layout/DashboardLayout'
import {
  CATEGORY_LABELS,
  notificationCategories,
  STATUS_OPTIONS,
} from '@/components/Notifications/filterOptions'
import { NotificationList } from '@/components/Notifications/NotificationList'
import {
  ALL_ORGANIZATIONS,
  useNotificationFilters,
} from '@/components/Notifications/useNotificationFilters'
import {
  useInboxUnreadCount,
  useMarkInboxRead,
} from '@/hooks/queries/notifications'
import type { schemas } from '@polar-sh/client'
import {
  Button,
  SegmentedControl,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'

const ALL_CATEGORIES = 'all'

const NotificationsPage = ({
  organization: currentOrganization,
}: {
  organization: schemas['Organization']
}) => {
  const {
    filters,
    organization,
    organizations,
    hasSeveralOrganizations,
    setStatus,
    setOrganizationId,
    setCategory,
  } = useNotificationFilters(currentOrganization)
  const { data: unreadCount = 0 } = useInboxUnreadCount(filters.organizationId)
  const markAllRead = useMarkInboxRead()
  const settingsHref = `/dashboard/${currentOrganization.slug}/settings/notifications`

  return (
    <DashboardBody
      title="Notifications"
      header={
        <Box alignItems="center" columnGap="s">
          {unreadCount > 0 && !filters.category && (
            <Button
              variant="secondary"
              loading={markAllRead.isPending}
              onClick={() => markAllRead.mutate(filters.organizationId)}
            >
              Mark all as read
            </Button>
          )}
          <Link href={settingsHref}>
            <Button variant="ghost" asChild>
              Settings
            </Button>
          </Link>
        </Box>
      }
    >
      <Box flexDirection="column" rowGap="xl">
        <Box alignItems="center" gap="s" flexWrap="wrap">
          <Box flexShrink={0}>
            <SegmentedControl
              options={STATUS_OPTIONS}
              value={filters.status}
              onChange={setStatus}
            />
          </Box>
          {hasSeveralOrganizations && (
            <Box width={200} flexShrink={0}>
              <Select
                value={organization?.id ?? ALL_ORGANIZATIONS}
                onValueChange={setOrganizationId}
              >
                <SelectTrigger aria-label="Organization">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL_ORGANIZATIONS}>
                    All organizations
                  </SelectItem>
                  {organizations.map(({ id, display_name }) => (
                    <SelectItem key={id} value={id}>
                      {display_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Box>
          )}
          <Box width={160} flexShrink={0}>
            <Select
              value={filters.category ?? ALL_CATEGORIES}
              onValueChange={(value) =>
                setCategory(
                  notificationCategories.find(
                    (category) => category === value,
                  ) ?? null,
                )
              }
            >
              <SelectTrigger aria-label="Category">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_CATEGORIES}>All categories</SelectItem>
                {notificationCategories.map((category) => (
                  <SelectItem key={category} value={category}>
                    {CATEGORY_LABELS[category]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Box>
        </Box>
        <NotificationList
          filters={filters}
          variant="page"
          showOrganization={!organization}
          organizationName={
            hasSeveralOrganizations ? organization?.display_name : undefined
          }
          settingsHref={settingsHref}
          onViewAll={() => setStatus('all')}
        />
      </Box>
    </DashboardBody>
  )
}

export default NotificationsPage
