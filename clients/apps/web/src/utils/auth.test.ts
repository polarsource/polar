import type { Client, schemas } from '@polar-sh/client'
import { describe, expect, it, vi } from 'vitest'
import {
  checkAuthenticationSession,
  getAuthenticationSessionRedirectPath,
} from './auth'

const makeApi = (
  status: number,
  ok: boolean,
  error?: unknown,
  data?: unknown,
): Client =>
  ({
    GET: vi.fn().mockResolvedValue({
      error,
      data,
      response: { ok, status, headers: new Headers() },
    }),
  }) as unknown as Client

const makeAuthenticationSession = (
  available_factors: schemas['AuthenticationSession']['available_factors'],
): schemas['AuthenticationSession'] =>
  ({
    available_factors,
  }) as schemas['AuthenticationSession']

describe('checkAuthenticationSession', () => {
  it('returns null on 429 instead of throwing', async () => {
    // The proxy redirects rate-limited users to /auth, which calls this — so a
    // 429 here must degrade to the login form, not crash the page.
    await expect(
      checkAuthenticationSession(makeApi(429, false)),
    ).resolves.toBeNull()
  })

  it('still throws on unexpected non-OK responses (e.g. 500)', async () => {
    await expect(
      checkAuthenticationSession(makeApi(500, false)),
    ).rejects.toThrow('Unexpected response from /v1/auth/status: 500')
  })

  it('returns null for an InvalidAuthenticationSession error', async () => {
    await expect(
      checkAuthenticationSession(
        makeApi(401, false, { error: 'InvalidAuthenticationSession' }),
      ),
    ).resolves.toBeNull()
  })

  it('returns null when the session only accepts SSO', async () => {
    const session = makeAuthenticationSession([
      {
        type: 'sso',
        connection_id: 'connection-id',
        organization_slug: 'acme',
        name: null,
      },
    ])

    await expect(
      checkAuthenticationSession(makeApi(200, true, undefined, session)),
    ).resolves.toBeNull()
  })

  it('keeps a session that also accepts a standard login method', async () => {
    const session = makeAuthenticationSession([
      {
        type: 'sso',
        connection_id: 'connection-id',
        organization_slug: 'acme',
        name: null,
      },
      { type: 'email_otp' },
    ])

    await expect(
      checkAuthenticationSession(makeApi(200, true, undefined, session)),
    ).resolves.toBe(session)
  })
})

describe('getAuthenticationSessionRedirectPath', () => {
  it('returns null when there is no authentication session', () => {
    expect(getAuthenticationSessionRedirectPath(null)).toBeNull()
  })

  it('redirects to TOTP when available', () => {
    expect(
      getAuthenticationSessionRedirectPath(
        makeAuthenticationSession([{ type: 'totp' }]),
      ),
    ).toBe('/auth/totp')
  })

  it('redirects to backup codes when that is the only available step-1 factor', () => {
    expect(
      getAuthenticationSessionRedirectPath(
        makeAuthenticationSession([{ type: 'backup_codes' }]),
      ),
    ).toBe('/auth/backup-codes')
  })

  it('prioritizes TOTP when both TOTP and backup codes are available', () => {
    expect(
      getAuthenticationSessionRedirectPath(
        makeAuthenticationSession([{ type: 'backup_codes' }, { type: 'totp' }]),
      ),
    ).toBe('/auth/totp')
  })
})
