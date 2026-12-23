import type { InboxNotification } from '@/hooks/queries/notifications'
import { differenceInCalendarDays, format } from 'date-fns'

const formatDay = (date: Date, now: Date) => {
  const daysAgo = differenceInCalendarDays(now, date)
  if (daysAgo <= 0) return 'Today'
  if (daysAgo === 1) return 'Yesterday'
  return format(date, 'MMM d, yyyy')
}

export const groupByDay = (notifications: InboxNotification[], now: Date) => {
  const groups: { day: string; items: InboxNotification[] }[] = []
  for (const notification of notifications) {
    const day = formatDay(new Date(notification.created_at), now)
    const group = groups.at(-1)
    if (group?.day === day) {
      group.items.push(notification)
    } else {
      groups.push({ day, items: [notification] })
    }
  }
  return groups
}
