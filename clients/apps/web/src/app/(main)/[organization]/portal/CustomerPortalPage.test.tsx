import type { schemas } from '@polar-sh/client'
import { beforeEach, expect, it, vi } from 'vitest'
import { CustomerPortalPage } from './CustomerPortalPage'
import Settings from './settings/page'
import Usage from './usage/page'

const get = vi.hoisted(() => vi.fn())

vi.mock('next/headers', () => ({
  headers: async () => new Headers({ 'accept-language': 'en' }),
}))
vi.mock('@/utils/client/serverside', () => ({
  getServerSideAPI: async () => ({ GET: get }),
}))
vi.mock('./Navigation', () => ({ Navigation: () => null }))
vi.mock('./PortalShell', () => ({ PortalShell: () => null }))
vi.mock('./usage/UsagePage', () => ({ default: () => null }))
vi.mock('@/components/CustomerPortal/CustomerPortalSettings', () => ({
  CustomerPortalSettings: () => null,
}))

const organization = {
  slug: 'example',
  organization_features: { checkout_localization_enabled: true },
} as schemas['CustomerOrganization']
const searchParams = { member_session_token: 'member-session' }
const pageProps = {
  params: Promise.resolve({ organization: 'example' }),
  searchParams: Promise.resolve(searchParams),
}
const user = '/v1/customer-portal/customer-session/user'
const introspect = '/v1/customer-portal/customer-session/introspect'

beforeEach(() => {
  get.mockReset().mockImplementation(async (path: string) => {
    switch (path) {
      case '/v1/customer-portal/organizations/{slug}':
        return { data: { organization }, response: new Response() }
      case user:
        return {
          data: { type: 'member', role: 'member', locale: 'fr' },
          response: new Response(),
        }
      case introspect:
        return { data: {}, response: new Response() }
      default:
        throw new Error(`Unexpected portal request to ${path}`)
    }
  })
})

it('uses the customer locale from the member session before the browser locale', async () => {
  const page = await CustomerPortalPage({
    organization,
    searchParams,
    children: null,
  })

  expect(page.props.sidebar.props.locale).toBe('fr')
})

it('falls back to the browser locale when the customer has no locale', async () => {
  get.mockResolvedValueOnce({ data: { locale: null } })

  const page = await CustomerPortalPage({
    organization,
    searchParams,
    children: null,
  })

  expect(page.props.sidebar.props.locale).toBe('en')
})

it('checks the session for usage without fetching billing information', async () => {
  await Usage(pageProps)

  expect(get).toHaveBeenCalledWith(introspect, { cache: 'no-store' })
})

it('redirects a regular member away from settings without fetching billing information', async () => {
  await expect(Settings(pageProps)).rejects.toMatchObject({
    digest: expect.stringContaining(
      '/example/portal?member_session_token=member-session',
    ),
  })
})

it.each([
  ['settings', Settings],
  ['usage', Usage],
] as const)(
  'sends an expired session back to sign-in from %s',
  async (path, page) => {
    get
      .mockResolvedValueOnce({
        data: { organization },
        response: new Response(),
      })
      .mockResolvedValueOnce({ response: new Response(null, { status: 401 }) })

    await expect(page(pageProps)).rejects.toMatchObject({
      digest: expect.stringContaining(
        `/example/portal/request?return_to=%2Fexample%2Fportal%2F${path}`,
      ),
    })
  },
)
