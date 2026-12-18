import { describe, expect, it } from 'vitest'
import {
  getPortalPathForCurrentSlug,
  getPortalSignInRedirect,
  getPortalSignInURL,
} from './customerPortal'

describe('getPortalSignInRedirect', () => {
  it.each([
    [undefined, '/acme/portal/'],
    ['/acme/portal/orders/123?tab=1', '/acme/portal/orders/123?tab=1'],
    ['/other/portal/', '/acme/portal/'],
    ['https://evil.com/acme/portal/', '/acme/portal/'],
    ['//evil.com/acme/portal/', '/acme/portal/'],
    ['/acme/portal/../../dashboard', '/acme/portal/'],
    ['/acme/portal/../../other/portal/', '/acme/portal/'],
    ['/acme/portal/%2e%2e/%2e%2e/dashboard', '/acme/portal/'],
    ['/acme/portal/..\\..\\dashboard', '/acme/portal/'],
  ])('%s -> %s', (returnTo, expected) => {
    expect(getPortalSignInRedirect('acme', returnTo)).toBe(expected)
  })
})

describe('getPortalSignInURL', () => {
  it('returns to the page the customer came from', () => {
    const url = new URL(
      getPortalSignInURL('acme', 'orders/123'),
      'https://polar.sh',
    )
    expect(url.pathname).toBe('/acme/portal/request')
    expect(url.searchParams.get('return_to')).toBe('/acme/portal/orders/123')
  })

  it('keeps the search params on both URLs', () => {
    const url = new URL(
      getPortalSignInURL('acme', 'settings', { locale: 'fr' }),
      'https://polar.sh',
    )
    expect(url.searchParams.get('locale')).toBe('fr')
    expect(url.searchParams.get('return_to')).toBe(
      '/acme/portal/settings?locale=fr',
    )
  })

  it('builds a return_to that sign-in accepts', () => {
    const returnTo = new URL(
      getPortalSignInURL('acme', 'subscriptions/abc', { locale: 'fr' }),
      'https://polar.sh',
    ).searchParams.get('return_to')
    expect(getPortalSignInRedirect('acme', returnTo)).toBe(returnTo)
  })
})

describe('getPortalPathForCurrentSlug', () => {
  it.each([
    ['/old/portal/orders/123?tab=1', '/acme/portal/orders/123?tab=1'],
    ['/old/portal', '/acme/portal'],
    [null, '/acme/portal'],
  ])('%s -> %s', (requestPath, expected) => {
    expect(getPortalPathForCurrentSlug(requestPath, 'old', 'acme')).toBe(
      expected,
    )
  })
})
