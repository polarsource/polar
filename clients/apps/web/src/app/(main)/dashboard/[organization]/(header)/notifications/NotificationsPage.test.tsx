import { NotificationsPopover } from '@/components/Notifications/NotificationsPopover'
import {
  acme,
  acmeLabs,
  createNotification,
  INBOX_URL,
  renderInbox,
  serveInbox,
} from '@/test-utils/inbox'
import { server } from '@/test-utils/server'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { subDays } from 'date-fns'
import { http, HttpResponse } from 'msw'
import type { ReactNode } from 'react'
import { expect, it, onTestFinished, vi } from 'vitest'
import NotificationsPage from './NotificationsPage'

vi.mock('@/components/Layout/DashboardLayout', () => ({
  DashboardBody: ({
    header,
    children,
  }: {
    header: ReactNode
    children: ReactNode
  }) => (
    <>
      {header}
      {children}
    </>
  ),
}))

const renderPage = (options?: Parameters<typeof renderInbox>[1]) =>
  renderInbox(
    <>
      <NotificationsPopover />
      <NotificationsPage organization={acme} />
    </>,
    options,
  )

const bell = (name: string) => screen.findByRole('button', { name })

const choose = async (filter: string, option: string) => {
  fireEvent.keyDown(screen.getByRole('combobox', { name: filter }), {
    key: 'Enter',
  })
  fireEvent.keyDown(await screen.findByRole('option', { name: option }), {
    key: 'Enter',
  })
}

const labsAlert = createNotification({
  id: 'notification_2',
  title: 'File flagged',
  category: 'security',
  organization: acmeLabs,
})

it.each([
  ['', ['Ada Byron purchased'], 'organization_id=org_1', 0],
  ['?organization_id=all', ['Ada Byron purchased', 'File flagged'], '', 2],
  [
    '?organization_id=org_2&category=security&status=unread',
    ['File flagged'],
    'unread=true&organization_id=org_2&category=security',
    0,
  ],
])(
  'reads its filters from the URL "%s"',
  async (searchParams, titles, query, organizationNames) => {
    const reads = serveInbox([createNotification(), labsAlert])
    renderPage({ searchParams })

    const rows = await screen.findAllByRole('listitem')

    expect(rows).toHaveLength(titles.length)
    titles.forEach((title, index) =>
      expect(within(rows[index]).getByText(title)).toBeInTheDocument(),
    )
    expect(screen.queryAllByText(/ · Acme/)).toHaveLength(organizationNames)
    expect(reads).toContain(query ? `${INBOX_URL}?${query}` : INBOX_URL)
  },
)

it('writes its filters to the URL', async () => {
  serveInbox([createNotification()])
  // jsdom has no scrollIntoView, which an open select calls.
  Element.prototype.scrollIntoView = () => {}
  onTestFinished(() => {
    Reflect.deleteProperty(Element.prototype, 'scrollIntoView')
  })
  const onUrlUpdate = vi.fn()
  renderPage({ onUrlUpdate })
  const url = () => onUrlUpdate.mock.lastCall?.[0].queryString

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))
  await waitFor(() => expect(url()).toBe('?status=unread'))
  await choose('Organization', 'All organizations')
  await waitFor(() => expect(url()).toBe('?status=unread&organization_id=all'))
  await choose('Category', 'Sales')
  await waitFor(() =>
    expect(url()).toBe('?status=unread&organization_id=all&category=sales'),
  )
  await choose('Organization', 'Acme')
  await waitFor(() => expect(url()).toBe('?status=unread&category=sales'))
})

it('groups the rows by day', async () => {
  const now = new Date()
  serveInbox([
    createNotification({ id: '1', created_at: now.toISOString() }),
    createNotification({ id: '2', created_at: subDays(now, 1).toISOString() }),
    createNotification({ id: '3', created_at: '2026-01-05T12:00:00Z' }),
    createNotification({ id: '4', created_at: '2026-01-05T11:00:00Z' }),
  ])
  renderPage()
  await screen.findAllByRole('listitem')

  const days = screen
    .getAllByRole('heading')
    .map((heading) => [
      heading.textContent,
      within(heading.closest('section')!).getAllByRole('listitem').length,
    ])

  expect(days).toEqual([
    ['Today', 1],
    ['Yesterday', 1],
    ['Jan 5, 2026', 2],
  ])
})

it('loads the page after the last row', async () => {
  const reads = serveInbox(
    ['1', '2', '3'].map((id) => createNotification({ id })),
    { pageSize: 2 },
  )
  renderPage()

  fireEvent.click(await screen.findByRole('button', { name: 'Load more' }))

  await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(3))
  expect(reads.at(-1)).toBe(`${INBOX_URL}?cursor=2&organization_id=org_1`)
  expect(
    screen.queryByRole('button', { name: 'Load more' }),
  ).not.toBeInTheDocument()
})

it.each(['?status=unread', '?status=unread&category=sales'])(
  'takes a row marked read out of the unread list "%s"',
  async (searchParams) => {
    serveInbox([
      createNotification(),
      createNotification({ id: 'notification_3', title: 'Second sale' }),
      labsAlert,
    ])
    renderPage({ searchParams })
    expect(await bell('Notifications, 3 unread')).toBeInTheDocument()
    const [row] = await screen.findAllByRole('listitem')

    fireEvent.click(within(row).getByRole('button', { name: 'Mark as read' }))

    expect(await bell('Notifications, 2 unread')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText('Second sale')).toBeInTheDocument()
  },
)

it('fetches the next page once every loaded row is read', async () => {
  serveInbox(
    [
      createNotification(),
      createNotification({ id: 'notification_3', title: 'Second sale' }),
    ],
    { pageSize: 1 },
  )
  renderPage({ searchParams: '?status=unread' })
  await screen.findByText('Ada Byron purchased')

  fireEvent.click(screen.getByRole('button', { name: 'Mark as read' }))

  expect(await screen.findByText('Second sale')).toBeInTheDocument()
  expect(screen.queryByText('Ada Byron purchased')).not.toBeInTheDocument()
})

it('leaves a row marked as unread to the page the API serves it on', async () => {
  serveInbox(
    [
      createNotification({
        id: 'd',
        title: 'Sale d',
        created_at: '2026-12-02T10:00:00Z',
      }),
      createNotification({ id: 'c', title: 'Sale c' }),
      createNotification({
        id: 'b',
        title: 'Sale b',
        read_at: '2026-12-01T11:00:00Z',
      }),
      createNotification({ id: 'a', title: 'Sale a' }),
    ],
    { pageSize: 2 },
  )
  renderPage({ searchParams: '?status=unread' })
  expect(await screen.findAllByRole('listitem')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Load more' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as unread' }))
  await bell('Notifications, 4 unread')

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))

  expect(
    screen.getAllByText(/^Sale/).map((title) => title.textContent),
  ).toEqual(['Sale d', 'Sale c'])
})

it('puts a row newer than the cursor by microseconds back on its page', async () => {
  serveInbox(
    [
      createNotification({
        id: 'd',
        title: 'Sale d',
        created_at: '2026-12-02T10:00:00Z',
      }),
      createNotification({
        id: 'b',
        title: 'Sale b',
        created_at: '2026-12-01T10:00:00.000200Z',
        read_at: '2026-12-01T11:00:00Z',
      }),
      createNotification({
        id: 'c',
        title: 'Sale c',
        created_at: '2026-12-01T10:00:00.000100Z',
      }),
      createNotification({ id: 'a', title: 'Sale a' }),
    ],
    { pageSize: 2 },
  )
  renderPage({ searchParams: '?status=unread' })
  expect(await screen.findAllByRole('listitem')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'All' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Mark as unread' }))
  await bell('Notifications, 4 unread')

  fireEvent.click(screen.getByRole('button', { name: 'Unread' }))

  expect(
    screen.getAllByText(/^Sale/).map((title) => title.textContent),
  ).toEqual(['Sale d', 'Sale b', 'Sale c'])
})

it('hides "Mark all as read" once the last unread row of the organization is read', async () => {
  serveInbox([createNotification(), labsAlert])
  renderPage()
  await screen.findByRole('button', { name: 'Mark all as read' })

  fireEvent.click(await screen.findByRole('button', { name: 'Mark as read' }))

  expect(await bell('Notifications, 1 unread')).toBeInTheDocument()
  expect(
    screen.queryByRole('button', { name: 'Mark all as read' }),
  ).not.toBeInTheDocument()
})

const serveReadAll = () => {
  const bodies: unknown[] = []
  server.use(
    http.post(`${INBOX_URL}/read-all`, async ({ request }) => {
      const text = await request.text()
      bodies.push(text ? JSON.parse(text) : null)
      return new HttpResponse(null, { status: 204 })
    }),
  )
  return bodies
}

it.each([
  [
    '',
    { organization_id: 'org_1' },
    'Notifications, 1 unread',
    ['File flagged'],
  ],
  ['?organization_id=all', null, 'Notifications', []],
])(
  'marks the selected organization read with "%s"',
  async (searchParams, body, bellName, unreadTitles) => {
    serveInbox([createNotification(), labsAlert])
    const bodies = serveReadAll()
    renderPage({ searchParams })
    fireEvent.click(await bell('Notifications, 2 unread'))
    await within(await screen.findByRole('dialog')).findAllByRole('listitem')
    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' })

    fireEvent.click(
      await screen.findByRole('button', { name: 'Mark all as read' }),
    )
    fireEvent.click(await bell(bellName))

    expect(bodies).toEqual([body])
    expect(
      within(screen.getByRole('dialog'))
        .queryAllByText(/purchased|flagged/)
        .map((title) => title.textContent),
    ).toEqual(unreadTitles)
  },
)

it('clears a capped count when the member has one organization', async () => {
  serveInbox([createNotification()], { unreadCount: 100 })
  serveReadAll()
  renderPage({ organizations: [acme] })
  await bell('Notifications, 99+ unread')

  fireEvent.click(
    await screen.findByRole('button', { name: 'Mark all as read' }),
  )

  expect(await bell('Notifications')).toBeInTheDocument()
})

it('hides "Mark all as read" under a category filter', async () => {
  serveInbox([createNotification()])
  const { queryClient } = renderPage({ searchParams: '?category=sales' })
  await screen.findByRole('listitem')
  await waitFor(() => expect(queryClient.isFetching()).toBe(0))

  expect(
    screen.queryByRole('button', { name: 'Mark all as read' }),
  ).not.toBeInTheDocument()
})

it.each([
  ['?status=unread', 'No unread notifications for Acme.'],
  ['?status=unread&organization_id=all', 'No unread notifications.'],
  ['?category=security', 'No security notifications yet'],
])('says which list is empty for "%s"', async (searchParams, text) => {
  serveInbox([])
  renderPage({ searchParams })

  expect(await screen.findByText(text)).toBeInTheDocument()
})
