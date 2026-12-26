import { toast } from '@/components/Toast/use-toast'
import { useAuth } from '@/hooks/auth'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import {
  InfiniteData,
  QueryClient,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { defaultRetry } from './retry'

export type InboxNotification = schemas['InboxNotification']

export const inboxStatusValues = ['all', 'unread'] as const

export interface InboxFilters {
  status: (typeof inboxStatusValues)[number]
  organizationId?: string
  category?: schemas['NotificationCategory']
}

export const INBOX_UNREAD_COUNT_MAX = 100

interface InboxPage {
  items: InboxNotification[]
  // Kept whole: its row can leave `items` while the next page starts after it.
  cursor: InboxNotification | undefined
}

const INBOX_KEY = ['notifications', 'inbox']
const UNREAD_COUNT_KEY = ['notifications', 'unread_count']

const inboxKey = (filters: InboxFilters) => [...INBOX_KEY, filters]
const unreadCountKey = (organizationId?: string) => [
  ...UNREAD_COUNT_KEY,
  { organizationId },
]

export const useInboxNotifications = (filters: InboxFilters) =>
  useInfiniteQuery({
    queryKey: inboxKey(filters),
    queryFn: async ({ pageParam }): Promise<InboxPage> => {
      const { items, pagination } = await unwrap(
        api.GET('/v1/notifications/inbox', {
          params: {
            query: {
              cursor: pageParam,
              unread: filters.status === 'unread' ? true : undefined,
              organization_id: filters.organizationId,
              category: filters.category,
            },
          },
        }),
      )
      return {
        items,
        cursor: pagination.has_next_page ? items.at(-1) : undefined,
      }
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.cursor?.id,
    retry: defaultRetry,
    staleTime: 0,
  })

export const useInboxUnreadCount = (organizationId?: string) =>
  useQuery({
    queryKey: unreadCountKey(organizationId),
    queryFn: async () => {
      const { count } = await unwrap(
        api.GET('/v1/notifications/inbox/unread-count', {
          params: { query: { organization_id: organizationId } },
        }),
      )
      return count
    },
    retry: defaultRetry,
    refetchInterval: 60_000,
    refetchOnWindowFocus: 'always',
  })

// A first load has no data to fall back on: cancelling it would leave its list
// loading forever.
const cancelRefetches = (queryClient: QueryClient) =>
  queryClient.cancelQueries({
    queryKey: ['notifications'],
    predicate: (query) => query.state.data !== undefined,
  })

const updateInboxItems = (
  queryClient: QueryClient,
  status: InboxFilters['status'],
  update: (items: InboxNotification[]) => InboxNotification[],
) =>
  queryClient.setQueriesData<InfiniteData<InboxPage>>(
    { queryKey: inboxKey({ status }) },
    (data) =>
      data && {
        ...data,
        pages: data.pages.map((page) => ({
          ...page,
          items: update(page.items),
        })),
      },
  )

const matchesFilters = (
  { organization, category }: InboxNotification,
  filters: InboxFilters,
) =>
  (!filters.organizationId || filters.organizationId === organization.id) &&
  (!filters.category || filters.category === category)

// In microseconds, the precision the API orders by: `Date.parse` stops at the
// millisecond.
const createdAt = ({ created_at }: InboxNotification) =>
  Date.parse(created_at) * 1000 +
  Number(/\.\d{3}(\d{1,3})/.exec(created_at)?.[1].padEnd(3, '0') ?? 0)

// The API's order: created_at DESC, id DESC.
const inboxOrder = (a: InboxNotification, b: InboxNotification) =>
  createdAt(b) - createdAt(a) || (a.id < b.id ? 1 : a.id > b.id ? -1 : 0)

const insertInboxItem = (
  pages: InboxPage[],
  notification: InboxNotification,
) => {
  // -1 when the row is older than every loaded one: it comes with a later page.
  const target = pages.findIndex(
    ({ cursor }) => !cursor || inboxOrder(notification, cursor) <= 0,
  )
  return pages.map((page, index) =>
    index === target
      ? {
          ...page,
          items: [
            ...page.items.filter(({ id }) => id !== notification.id),
            notification,
          ].sort(inboxOrder),
        }
      : page,
  )
}

// The inbox is read from a replica: right after a write, a refetch can still
// return the previous state. The mutations write their result to the cache.
export const useMarkInboxNotification = () => {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, read }: { id: string; read: boolean }) =>
      unwrap(
        api.PATCH('/v1/notifications/inbox/{id}', {
          params: { path: { id } },
          body: { read },
        }),
      ),
    onSuccess: async (notification, { id, read }) => {
      await cancelRefetches(queryClient)
      updateInboxItems(queryClient, 'all', (items) =>
        items.map((item) => (item.id === id ? notification : item)),
      )
      if (read) {
        updateInboxItems(queryClient, 'unread', (items) =>
          items.filter((item) => item.id !== id),
        )
      } else {
        queryClient.setQueriesData<InfiniteData<InboxPage>>(
          {
            queryKey: inboxKey({ status: 'unread' }),
            predicate: ({ queryKey }) =>
              matchesFilters(notification, queryKey.at(-1) as InboxFilters),
          },
          (data) =>
            data && {
              ...data,
              pages: insertInboxItem(data.pages, notification),
            },
        )
      }
      for (const organizationId of [undefined, notification.organization.id]) {
        queryClient.setQueryData<number>(
          unreadCountKey(organizationId),
          (count) =>
            count === undefined || count === INBOX_UNREAD_COUNT_MAX
              ? count
              : Math.max(0, count + (read ? -1 : 1)),
        )
      }
    },
    onError: () => {
      toast({ title: "Couldn't update the notification" })
    },
  })
}

export const useMarkInboxRead = () => {
  const queryClient = useQueryClient()
  const { userOrganizations } = useAuth()

  const updateTotalCount = (organizationId: string) => {
    const total = queryClient.getQueryData<number>(unreadCountKey())
    const count = queryClient.getQueryData<number>(
      unreadCountKey(organizationId),
    )
    if (
      total === undefined ||
      count === undefined ||
      total === INBOX_UNREAD_COUNT_MAX
    ) {
      return queryClient.invalidateQueries({
        queryKey: unreadCountKey(),
        exact: true,
      })
    }
    queryClient.setQueryData(unreadCountKey(), Math.max(0, total - count))
  }

  return useMutation({
    mutationFn: async (organizationId: string | undefined) => {
      const { error } = await api.POST('/v1/notifications/inbox/read-all', {
        body: organizationId ? { organization_id: organizationId } : undefined,
      })
      if (error) {
        throw error
      }
    },
    onSuccess: async (_, organizationId) => {
      await cancelRefetches(queryClient)
      const readAt = new Date().toISOString()
      const isMarked = (item: InboxNotification) =>
        matchesFilters(item, { status: 'unread', organizationId })
      updateInboxItems(queryClient, 'all', (items) =>
        items.map((item) =>
          isMarked(item) ? { ...item, read_at: item.read_at ?? readAt } : item,
        ),
      )
      updateInboxItems(queryClient, 'unread', (items) =>
        items.filter((item) => !isMarked(item)),
      )
      queryClient.setQueriesData<InfiniteData<InboxPage>>(
        {
          queryKey: inboxKey({
            status: 'unread',
            ...(organizationId && { organizationId }),
          }),
        },
        (data) =>
          data && {
            pages: [{ items: [], cursor: undefined }],
            pageParams: [undefined],
          },
      )
      if (organizationId && userOrganizations.length > 1) {
        updateTotalCount(organizationId)
        queryClient.setQueryData(unreadCountKey(organizationId), 0)
      } else {
        queryClient.setQueriesData({ queryKey: UNREAD_COUNT_KEY }, 0)
      }
    },
    onError: () => {
      toast({ title: "Couldn't mark the notifications as read" })
    },
  })
}

export const useListNotificationRecipients = () => {
  return useQuery({
    queryKey: ['notification_recipients'],
    queryFn: () => unwrap(api.GET('/v1/notifications/recipients')),
    retry: defaultRetry,
  })
}
