import { toast } from '@/components/Toast/use-toast'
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

export type InboxFilter = 'unread' | 'all'

export const INBOX_UNREAD_COUNT_MAX = 100

interface InboxPage {
  items: InboxNotification[]
  nextCursor: string | undefined
}

const INBOX_KEY = ['notifications', 'inbox']
const UNREAD_COUNT_KEY = ['notifications', 'unread_count']

export const useInboxNotifications = (filter: InboxFilter) =>
  useInfiniteQuery({
    queryKey: [...INBOX_KEY, filter],
    queryFn: async ({ pageParam }): Promise<InboxPage> => {
      const { items, pagination } = await unwrap(
        api.GET('/v1/notifications/inbox', {
          params: {
            query: {
              cursor: pageParam,
              unread: filter === 'unread' ? true : undefined,
            },
          },
        }),
      )
      return {
        items,
        nextCursor: pagination.has_next_page ? items.at(-1)?.id : undefined,
      }
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.nextCursor,
    retry: defaultRetry,
    staleTime: 0,
  })

export const useInboxUnreadCount = () =>
  useQuery({
    queryKey: UNREAD_COUNT_KEY,
    queryFn: async () => {
      const { count } = await unwrap(
        api.GET('/v1/notifications/inbox/unread-count'),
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
  filter: InboxFilter,
  update: (items: InboxPage['items']) => InboxPage['items'],
) =>
  queryClient.setQueriesData<InfiniteData<InboxPage>>(
    { queryKey: [...INBOX_KEY, filter] },
    (data) =>
      data && {
        ...data,
        pages: data.pages.map((page) => ({
          ...page,
          items: update(page.items),
        })),
      },
  )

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
        queryClient.removeQueries({ queryKey: [...INBOX_KEY, 'unread'] })
      }
      queryClient.setQueryData<number>(UNREAD_COUNT_KEY, (count) =>
        count === undefined || count === INBOX_UNREAD_COUNT_MAX
          ? count
          : Math.max(0, count + (read ? -1 : 1)),
      )
    },
    onError: () => {
      toast({ title: "Couldn't update the notification" })
    },
  })
}

export const useMarkInboxRead = () => {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const { error } = await api.POST('/v1/notifications/inbox/read-all')
      if (error) {
        throw error
      }
    },
    onSuccess: async () => {
      await cancelRefetches(queryClient)
      const readAt = new Date().toISOString()
      updateInboxItems(queryClient, 'all', (items) =>
        items.map((item) => ({ ...item, read_at: item.read_at ?? readAt })),
      )
      queryClient.setQueriesData<InfiniteData<InboxPage>>(
        { queryKey: [...INBOX_KEY, 'unread'] },
        (data) =>
          data && {
            pages: [{ items: [], nextCursor: undefined }],
            pageParams: [undefined],
          },
      )
      queryClient.setQueryData(UNREAD_COUNT_KEY, 0)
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
