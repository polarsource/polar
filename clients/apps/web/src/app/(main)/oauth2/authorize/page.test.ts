import { afterEach, describe, expect, it, vi } from 'vitest'
import Page from './page'

const { headers, redirect, api } = vi.hoisted(() => ({
  headers: new Headers(),
  redirect: vi.fn((url: string) => {
    throw new Error(url)
  }),
  api: vi.fn<typeof fetch>(),
}))

vi.mock('next/headers', () => ({
  headers: () => headers,
  cookies: () => 'polar_session=rotated',
}))
vi.mock('next/navigation', () => ({ redirect }))
vi.mock('@/utils/client', () => ({ getSSRHeaders: () => ({}) }))
vi.mock('./AuthorizePage', () => ({ default: () => null }))
vi.mock('./AuthorizeErrorPage', () => ({ default: () => null }))

afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
  headers.delete('x-polar-oauth-login')
})

describe('OAuth redirects', () => {
  it.each([
    ['prompt', 'login'],
    ['prompt', 'select_account'],
    ['prompt', 'login consent'],
    ['max_age', '0'],
    ['max_age', '30'],
  ])('preserves %s=%s through fresh login and consent', async (key, value) => {
    vi.stubGlobal('fetch', api)
    headers.set('x-polar-oauth-login', 'tab.secret')
    const params = {
      [key]: value,
      state: 'a+b&c',
      scope: 'openid',
      do_not_track: '1',
    }
    api.mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(
      Page({ searchParams: Promise.resolve(params) }),
    ).rejects.toThrow('/auth?')
    const login = new URL(redirect.mock.calls[0][0], 'https://polar.sh')
    expect(login.searchParams.get('reauth')).toBe('1')
    expect(login.searchParams.get('do_not_track')).toBe('1')
    expect(login.href).not.toContain('secret')
    const resume = new URL(login.searchParams.get('return_to')!, login)
    const searchParams = Object.fromEntries(resume.searchParams)
    expect(searchParams).toEqual({ ...params, polar_request: 'tab' })
    api.mockResolvedValueOnce(
      Response.json({}, { headers: { 'Polar-Consent': 'handle' } }),
    )
    const page = await Page({ searchParams: Promise.resolve(searchParams) })
    expect(page.props).toMatchObject({
      authorizationRequest: 'handle',
      searchParams: params,
    })
    const [[first, start], [second, resumed]] = api.mock.calls
    expect(first).toBe(second)
    expect(String(second)).not.toContain('polar_request')
    expect(new Headers(start?.headers).get('Polar-Login-Start')).toBe('secret')
    expect(new Headers(resumed?.headers).get('Polar-Login-Resume')).toBe(
      'secret',
    )
    expect(new Headers(resumed?.headers).get('Cookie')).toBe(
      'polar_session=rotated',
    )
  })

  it('does not retry a missing or previously used continuation', async () => {
    vi.stubGlobal('fetch', api)
    const searchParams = Promise.resolve({ polar_request: 'tab' })
    await Page({ searchParams })
    expect(api).not.toHaveBeenCalled()
    headers.set('x-polar-oauth-login', 'tab.secret')
    api.mockResolvedValueOnce(new Response(null, { status: 401 }))
    await Page({ searchParams })
    expect(redirect).not.toHaveBeenCalled()
  })
})
