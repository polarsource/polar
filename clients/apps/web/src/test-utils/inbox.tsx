import type { InboxNotification } from '@/hooks/queries/notifications'
import { AuthContext } from '@/providers/auth'
import type { schemas } from '@polar-sh/client'
import { SidebarProvider } from '@polar-sh/ui/components/atoms/Sidebar'
import { http, HttpResponse } from 'msw'
import { PathParamsContext } from 'next/dist/shared/lib/hooks-client-context.shared-runtime'
import {
  NuqsTestingAdapter,
  type OnUrlUpdateFunction,
} from 'nuqs/adapters/testing'
import type { ReactNode } from 'react'
import { renderWithProviders } from './render'
import { API_URL, server } from './server'

export const INBOX_URL = `${API_URL}/v1/notifications/inbox`

const createOrganization = (id: string, name: string, slug: string) =>
  ({
    id,
    name,
    display_name: name,
    slug,
    avatar_url: null,
    platform_id: null,
  }) as schemas['OrganizationWithRole']

export const acme = createOrganization('org_1', 'Acme', 'acme')
export const acmeLabs = createOrganization('org_2', 'Acme Labs', 'acme-labs')

export const createNotification = (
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
    organization: acme,
    target: { kind: 'order', id: 'order_1' },
    ...overrides,
  }) as InboxNotification

export const serveInbox = (
  notifications: InboxNotification[],
  {
    unreadCount,
    pageSize = 20,
  }: { unreadCount?: number; pageSize?: number } = {},
) => {
  const reads: string[] = []
  const select = (url: string) => {
    reads.push(url)
    const { searchParams } = new URL(url)
    const organizationId = searchParams.get('organization_id')
    const category = searchParams.get('category')
    return {
      searchParams,
      items: notifications.filter(
        (n) =>
          (!organizationId || n.organization.id === organizationId) &&
          (!category || n.category === category),
      ),
    }
  }
  server.use(
    http.get(INBOX_URL, ({ request }) => {
      const { items, searchParams } = select(request.url)
      const cursor = searchParams.get('cursor')
      const unread = searchParams.get('unread') === 'true'
      const rest = items
        .slice(items.findIndex((n) => n.id === cursor) + 1)
        .filter((n) => !unread || !n.read_at)
      return HttpResponse.json({
        items: rest.slice(0, pageSize),
        pagination: { has_next_page: rest.length > pageSize },
      })
    }),
    http.get(`${INBOX_URL}/unread-count`, ({ request }) => {
      const { items } = select(request.url)
      return HttpResponse.json({
        count: unreadCount ?? items.filter((n) => !n.read_at).length,
      })
    }),
    http.patch(`${INBOX_URL}/:id`, async ({ params, request }) => {
      const { read } = (await request.json()) as { read: boolean }
      const notification = notifications.find((n) => n.id === params.id)!
      notification.read_at = read ? '2026-12-01T11:00:00Z' : null
      return HttpResponse.json(notification)
    }),
  )
  return reads
}

export const renderInbox = (
  ui: ReactNode,
  {
    searchParams,
    onUrlUpdate,
    organizations = [acme, acmeLabs],
  }: {
    searchParams?: string
    onUrlUpdate?: OnUrlUpdateFunction
    organizations?: schemas['OrganizationWithRole'][]
  } = {},
) =>
  renderWithProviders(
    <AuthContext.Provider value={{ organizations } as schemas['UserRead']}>
      <PathParamsContext.Provider value={{ organization: 'acme' }}>
        <NuqsTestingAdapter
          hasMemory
          searchParams={searchParams}
          onUrlUpdate={onUrlUpdate}
        >
          <SidebarProvider>{ui}</SidebarProvider>
        </NuqsTestingAdapter>
      </PathParamsContext.Provider>
    </AuthContext.Provider>,
  )
