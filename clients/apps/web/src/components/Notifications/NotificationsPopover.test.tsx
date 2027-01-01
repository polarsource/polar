import { renderWithProviders } from '@/test-utils/render'
import { API_URL, apiError, server } from '@/test-utils/server'
import type { schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { expect, it } from 'vitest'
import { NotificationsPopover } from './NotificationsPopover'

const INBOX_URL = `${API_URL}/v1/notifications/inbox`

type InboxNotification = schemas['InboxNotification']

const createNotification = (
  overrides: Record<string, unknown> = {},
): InboxNotification =>
  ({
    id: 'notification_1',
    created_at: '2026-12-01T10:00:00Z',
    read_at: null,
    type: 'MaintainerNewProductSaleNotification',
    category: 'sales',
    title: 'Ada Byron purchased',
    subtitle: 'Pro license · $49.00',
    organization: { id: 'org_1', name: 'Acme', slug: 'acme', avatar_url: null },
    target: { kind: 'order', id: 'order_1' },
    payload: {},
    ...overrides,
  }) as InboxNotification

const serveInbox = (
  notifications: InboxNotification[],
  unreadCount = notifications.filter((n) => !n.read_at).length,
) => {
  const reads: string[] = []
  server.use(
    http.get(INBOX_URL, ({ request }) => {
      reads.push(request.url)
      const unread = new URL(request.url).searchParams.get('unread') === 'true'
      return HttpResponse.json({
        items: notifications.filter((n) => !unread || !n.read_at),
        pagination: { has_next_page: false },
      })
    }),
    http.get(`${INBOX_URL}/unread-count`, ({ request }) => {
      reads.push(request.url)
      return HttpResponse.json({ count: unreadCount })
    }),
  )
  return reads
}

const openPopover = async (bellName: string) => {
  const rendered = renderWithProviders(<NotificationsPopover />)
  fireEvent.click(await screen.findByRole('button', { name: bellName }))
  return rendered
}

const bell = (name: string) =>
  screen.findByLabelText(name, { selector: 'button' })

it('renders the title, subtitle and target the API serves', async () => {
  serveInbox([
    createNotification(),
    createNotification({
      id: 'notification_2',
      target: { kind: 'something_new', id: 'new_1' },
    }),
  ])
  await openPopover('Notifications, 2 unread')

  const [order, unknownTarget] = await screen.findAllByRole('listitem')

  expect(within(order).getByText('Ada Byron purchased')).toBeInTheDocument()
  expect(within(order).getByText('Pro license · $49.00')).toBeInTheDocument()
  expect(within(order).getByText('Unread')).toBeInTheDocument()
  expect(within(order).getByRole('link')).toHaveAttribute(
    'href',
    '/dashboard/acme/sales/order_1',
  )
  expect(within(unknownTarget).queryByRole('link')).not.toBeInTheDocument()
})

it.each([
  ['dispute', 'sales/disputes/target_1'],
  ['webhook_endpoint', 'settings/webhooks/endpoints/target_1'],
  ['merchant_migration', 'settings/migrations/target_1'],
  ['support_case', 'finance/account'],
  ['organization_domain', 'settings/domains'],
])('opens the page of a %s', async (kind, path) => {
  serveInbox([createNotification({ target: { kind, id: 'target_1' } })])
  await openPopover('Notifications, 1 unread')

  const row = await screen.findByRole('listitem')

  expect(within(row).getByRole('link')).toHaveAttribute(
    'href',
    `/dashboard/acme/${path}`,
  )
})

it.each([
  ['its own icon', {}, 'ShoppingBagOutlinedIcon'],
  ["its category's icon", { type: 'New' }, 'lucide-shopping-cart'],
  ['a bell', { type: 'New', category: 'new' }, 'lucide-bell'],
])('shows %s on a row', async (_, overrides, icon) => {
  serveInbox([createNotification(overrides)])
  await openPopover('Notifications, 1 unread')

  const row = await screen.findByRole('listitem')

  expect(
    row.querySelector(`.${icon}, [data-testid="${icon}"]`),
  ).toBeInTheDocument()
})

it.each([
  [0, 'Notifications', ''],
  [3, 'Notifications, 3 unread', '3'],
  [100, 'Notifications, 99+ unread', '99+'],
])('shows %i unread notifications on the bell', async (count, name, text) => {
  serveInbox([], count)
  const { queryClient } = renderWithProviders(<NotificationsPopover />)
  await waitFor(() => expect(queryClient.isFetching()).toBe(0))

  expect(screen.getByRole('button', { name }).textContent).toBe(text)
})

it('marks a row read without reading the inbox again', async () => {
  const notification = createNotification()
  const reads = serveInbox([
    notification,
    createNotification({ id: 'notification_2', title: 'Second sale' }),
  ])
  server.use(
    http.patch(`${INBOX_URL}/${notification.id}`, () =>
      HttpResponse.json({ ...notification, read_at: '2026-12-01T11:00:00Z' }),
    ),
  )
  await openPopover('Notifications, 2 unread')
  const [row] = await screen.findAllByRole('listitem')
  const readsBefore = reads.length

  fireEvent.click(within(row).getByRole('button', { name: 'Mark as read' }))

  expect(await bell('Notifications, 1 unread')).toBeInTheDocument()
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
  expect(screen.getByText('Second sale')).toBeInTheDocument()
  expect(reads).toHaveLength(readsBefore)
})

it('brings a row marked as unread back to the unread list', async () => {
  const notification = createNotification({ read_at: '2026-12-01T11:00:00Z' })
  serveInbox([notification])
  server.use(
    http.patch(`${INBOX_URL}/${notification.id}`, () => {
      notification.read_at = null
      return HttpResponse.json(notification)
    }),
  )
  await openPopover('Notifications')
  await screen.findByText("You're all caught up")
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as unread' }))
  expect(await bell('Notifications, 1 unread')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))

  expect(screen.queryByText("You're all caught up")).not.toBeInTheDocument()
  expect(await screen.findByRole('listitem')).toBeInTheDocument()
})

it('marks every row read without reading the inbox again', async () => {
  const reads = serveInbox([createNotification()], 100)
  server.use(
    http.post(
      `${INBOX_URL}/read-all`,
      () => new HttpResponse(null, { status: 204 }),
    ),
  )
  await openPopover('Notifications, 99+ unread')
  await screen.findByRole('listitem')
  const readsBefore = reads.length

  fireEvent.click(screen.getByRole('button', { name: 'Mark all as read' }))

  expect(await bell('Notifications')).toBeInTheDocument()
  expect(screen.getByText("You're all caught up")).toBeInTheDocument()
  expect(reads).toHaveLength(readsBefore)
})

it('keeps a row unread when the update fails', async () => {
  const notification = createNotification()
  serveInbox([notification])
  server.use(
    http.patch(`${INBOX_URL}/${notification.id}`, () =>
      apiError(500, 'InternalServerError'),
    ),
  )
  const { queryClient } = await openPopover('Notifications, 1 unread')
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as read' }))

  await waitFor(() =>
    expect(queryClient.getMutationCache().getAll()[0].state.status).toBe(
      'error',
    ),
  )
  expect(screen.getByRole('listitem')).toBeInTheDocument()
  expect(await bell('Notifications, 1 unread')).toBeInTheDocument()
})

it('goes from the loading state to the empty states', async () => {
  serveInbox([])
  await openPopover('Notifications')

  expect(screen.getByLabelText('Loading notifications')).toHaveAttribute(
    'aria-busy',
    'true',
  )
  expect(await screen.findByText("You're all caught up")).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'View all' }))

  expect(await screen.findByText('No notifications yet')).toBeInTheDocument()
})

it('retries after an error', async () => {
  serveInbox([createNotification()])
  server.use(
    http.get(INBOX_URL, () => apiError(404, 'ResourceNotFound'), {
      once: true,
    }),
  )
  await openPopover('Notifications, 1 unread')
  expect(
    await screen.findByText("Couldn't load notifications."),
  ).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

  expect(await screen.findByRole('listitem')).toBeInTheDocument()
})
