import { describe, expect, it } from 'vitest'
import {
  redactClaimTokens,
  redactEmailParams,
  redactSecretTokens,
} from './telemetry'

const TOKEN = 'polar_acl_Ab3dEf9hIjKlMnOpQrStUvWxYz0123456789abc0Xy1Z'

describe('redactClaimTokens', () => {
  it.each([
    [
      'claim page URL',
      `https://polar.sh/agent/claim?token=${TOKEN}&resume=1`,
      'https://polar.sh/agent/claim?token={link_token}&resume=1',
    ],
    [
      'encoded return_to',
      `/auth?return_to=%2Fagent%2Fclaim%3Ftoken%3D${TOKEN}`,
      '/auth?return_to=%2Fagent%2Fclaim%3Ftoken%3D{link_token}',
    ],
    [
      'claim summary API path',
      `GET https://api.polar.sh/v1/agent/claim/${TOKEN}`,
      'GET https://api.polar.sh/v1/agent/claim/{link_token}',
    ],
    [
      'other URL',
      'https://polar.sh/dashboard?token=polar_oat_x',
      'https://polar.sh/dashboard?token=polar_oat_x',
    ],
  ])('%s', (_, value, expected) => {
    expect(redactClaimTokens(value)).toBe(expected)
  })

  it('redacts nested values without mutating the input', () => {
    const timestamp = new Date()
    const breadcrumb = {
      category: 'navigation',
      data: { from: '/', to: `/agent/claim?token=${TOKEN}` },
      spans: [{ description: `GET /v1/agent/claim/${TOKEN}` }],
      timestamp,
    }

    expect(redactClaimTokens(breadcrumb)).toEqual({
      category: 'navigation',
      data: { from: '/', to: '/agent/claim?token={link_token}' },
      spans: [{ description: 'GET /v1/agent/claim/{link_token}' }],
      timestamp,
    })
    expect(breadcrumb.data.to).toContain(TOKEN)
  })

  it('replaces circular references instead of returning the unredacted ancestor', () => {
    const data: Record<string, unknown> = { url: `/agent/claim?token=${TOKEN}` }
    data.self = data

    expect(redactClaimTokens(data)).toEqual({
      url: '/agent/claim?token={link_token}',
      self: '[Circular]',
    })
  })

  it('redacts URL instances and keeps them as URLs', () => {
    const redacted = redactClaimTokens({
      url: new URL(`https://polar.sh/agent/claim?token=${TOKEN}`),
    }).url

    expect(redacted).toBeInstanceOf(URL)
    expect(redacted.href).not.toContain(TOKEN)
    expect(redacted.searchParams.get('token')).toBe('{link_token}')
  })
})

describe('redactEmailParams', () => {
  it.each([
    [
      'portal prefill link',
      '/org/portal/request?email=jane%40example.com&return_to=x',
      '/org/portal/request?email={email}&return_to=x',
    ],
    [
      'checkout link',
      'https://polar.sh/checkout/x?theme=dark&customer_email=jane@example.com#top',
      'https://polar.sh/checkout/x?theme=dark&customer_email={email}#top',
    ],
    [
      'encoded return_to',
      '/auth?return_to=%2Frequest%3Femail%3Djane%2540example.com%26id%3D1',
      '/auth?return_to=%2Frequest%3Femail%3D{email}%26id%3D1',
    ],
    [
      'autocapture elements chain',
      'a:attr__href="/request?email=jane%40example.com"href="/x"',
      'a:attr__href="/request?email={email}"href="/x"',
    ],
    [
      'other parameters',
      '/settings?update_email=verified&email_id=1',
      '/settings?update_email=verified&email_id=1',
    ],
  ])('%s', (_, value, expected) => {
    expect(redactEmailParams(value)).toBe(expected)
  })

  it('redacts URLs used as keys, as in heatmap data', () => {
    expect(
      redactEmailParams({ '/request?email=jane@example.com': [1] }),
    ).toEqual({ '/request?email={email}': [1] })
  })
})

describe('redactSecretTokens', () => {
  it.each([
    [
      'customer session token',
      '/acme/portal?customer_session_token=polar_cst_abc123&id=1',
      '/acme/portal?customer_session_token={token}&id=1',
    ],
    [
      'member session token',
      '/acme/portal?member_session_token=polar_mst_abc123',
      '/acme/portal?member_session_token={token}',
    ],
    [
      'encoded return_to',
      '/x?return_to=%2Fportal%3Fcustomer_session_token%3Dpolar_cst_abc123%26id%3D1',
      '/x?return_to=%2Fportal%3Fcustomer_session_token%3D{token}%26id%3D1',
    ],
    [
      'checkout client secret',
      '/checkout/polar_c_abc123/confirmation',
      '/checkout/{token}/confirmation',
    ],
    [
      'one-time link tokens',
      'polar_ac_a polar_cev_b polar_ev_c polar_oi_d polar_st_e',
      '{token} {token} {token} {token} {token}',
    ],
    [
      'Stripe intent secrets',
      '?payment_intent_client_secret=pi_1Ab_secret_Cd2&s=seti_3Ef_secret_Gh4',
      '?payment_intent_client_secret={token}&s={token}',
    ],
    [
      'public identifiers',
      '/checkout/polar_cl_abc123?client_id=polar_ci_abc123',
      '/checkout/polar_cl_abc123?client_id=polar_ci_abc123',
    ],
  ])('%s', (_, value, expected) => {
    expect(redactSecretTokens(value)).toBe(expected)
  })
})
