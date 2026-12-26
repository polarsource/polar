import {
  createNotification,
  INBOX_URL,
  renderInbox,
  serveInbox,
} from '@/test-utils/inbox'
import { apiError, server } from '@/test-utils/server'
import { setViewport } from '@/test-utils/viewport'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { expect, it } from 'vitest'
import { NotificationsPopover } from './NotificationsPopover'

const openPopover = async (bellName: string) => {
  const rendered = renderInbox(<NotificationsPopover />)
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
  expect(
    within(order).getByText('Pro license · $49.00 · Acme'),
  ).toBeInTheDocument()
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
  serveInbox([], { unreadCount: count })
  const { queryClient } = renderInbox(<NotificationsPopover />)
  await waitFor(() => expect(queryClient.isFetching()).toBe(0))

  expect(screen.getByRole('button', { name }).textContent).toBe(text)
})

it('marks a row read without reading the inbox again', async () => {
  const reads = serveInbox([
    createNotification(),
    createNotification({ id: 'notification_2', title: 'Second sale' }),
  ])
  await openPopover('Notifications, 2 unread')
  const [row] = await screen.findAllByRole('listitem')
  const readsBefore = reads.length

  fireEvent.click(within(row).getByRole('button', { name: 'Mark as read' }))

  expect(await bell('Notifications, 1 unread')).toBeInTheDocument()
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
  expect(screen.getByText('Second sale')).toBeInTheDocument()
  expect(reads).toHaveLength(readsBefore)
})

it('puts a row marked as unread back in its place in the unread list', async () => {
  serveInbox([
    createNotification({
      id: '3',
      title: 'Third sale',
      created_at: '2026-12-03T10:00:00Z',
    }),
    createNotification({
      id: '2',
      title: 'Second sale',
      created_at: '2026-12-02T10:00:00Z',
      read_at: '2026-12-02T11:00:00Z',
    }),
    createNotification({ id: '1', title: 'First sale' }),
  ])
  await openPopover('Notifications, 2 unread')
  expect(await screen.findAllByRole('listitem')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as unread' }))
  expect(await bell('Notifications, 3 unread')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))

  expect(
    screen.getAllByText(/sale$/).map((title) => title.textContent),
  ).toEqual(['Third sale', 'Second sale', 'First sale'])
})

it('puts back the row the next page starts after', async () => {
  serveInbox(
    [3, 2, 1].map((day) =>
      createNotification({
        id: `${day}`,
        title: `Sale ${day}`,
        created_at: `2026-12-0${day}T10:00:00Z`,
      }),
    ),
    { pageSize: 2 },
  )
  await openPopover('Notifications, 3 unread')
  const [, last] = await screen.findAllByRole('listitem')
  fireEvent.click(within(last).getByRole('button', { name: 'Mark as read' }))
  await bell('Notifications, 2 unread')
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as unread' }))
  await bell('Notifications, 3 unread')

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))

  expect(
    screen.getAllByText(/^Sale/).map((title) => title.textContent),
  ).toEqual(['Sale 3', 'Sale 2'])
})

it('marks every row read without reading the inbox again', async () => {
  const reads = serveInbox([createNotification()], { unreadCount: 100 })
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

  fireEvent.click(screen.getByRole('button', { name: 'All' }))

  expect(await screen.findByText('No notifications yet')).toBeInTheDocument()
})

it('retries after an error', async () => {
  serveInbox([createNotification()])
  server.use(http.get(INBOX_URL, () => apiError(404, 'ResourceNotFound')))
  await openPopover('Notifications, 1 unread')
  expect(
    await screen.findByText("Couldn't load notifications."),
  ).toBeInTheDocument()

  serveInbox([createNotification()])
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

  expect(await screen.findByRole('listitem')).toBeInTheDocument()
})

it('leads to the page instead of loading more', async () => {
  serveInbox(
    ['1', '2'].map((id) => createNotification({ id })),
    { pageSize: 1 },
  )
  await openPopover('Notifications, 2 unread')
  await screen.findByRole('listitem')

  expect(screen.getByRole('link', { name: 'View all' })).toHaveAttribute(
    'href',
    '/dashboard/acme/notifications?organization_id=all',
  )
  expect(
    screen.queryByRole('button', { name: 'Load more' }),
  ).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('link', { name: 'View all' }))

  await waitFor(() =>
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument(),
  )
})

it('opens the page from the bell on a small screen', async () => {
  setViewport({ width: 375 })
  serveInbox([createNotification()])
  renderInbox(<NotificationsPopover />)

  expect(
    await screen.findByRole('link', { name: 'Notifications, 1 unread' }),
  ).toHaveAttribute(
    'href',
    '/dashboard/acme/notifications?status=unread&organization_id=all',
  )
})
