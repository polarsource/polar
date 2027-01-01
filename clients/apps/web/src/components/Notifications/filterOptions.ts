import type { InboxFilters } from '@/hooks/queries/notifications'
import type { schemas } from '@polar-sh/client'

type NotificationCategory = schemas['NotificationCategory']

export const STATUS_OPTIONS: {
  value: InboxFilters['status']
  label: string
}[] = [
  { value: 'unread', label: 'Unread' },
  { value: 'all', label: 'All' },
]

export const CATEGORY_LABELS: Record<NotificationCategory, string> = {
  sales: 'Sales',
  disputes: 'Disputes',
  account: 'Account',
  security: 'Security',
  developers: 'Developers',
}

export const notificationCategories = Object.keys(
  CATEGORY_LABELS,
) as NotificationCategory[]
