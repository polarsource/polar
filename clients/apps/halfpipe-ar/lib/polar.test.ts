import { randomUUID } from 'node:crypto'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, test, vi } from 'vitest'
import { DEFAULT_METERS } from './meters'

vi.mock('@polar-sh/sdk/auth/polar-cli', () => ({
  polarCLI: () => () => 'cli.assertion.test',
}))

test('one platform exchange serves isolated organization workspaces', async ({
  onTestFinished,
}) => {
  const dir = await mkdtemp(path.join(tmpdir(), 'halfpipe-'))
  onTestFinished(async () => {
    vi.restoreAllMocks()
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
    await rm(dir, { recursive: true })
  })
  vi.stubEnv('POLAR_PLATFORM_ID', 'halfpipe')
  vi.stubEnv('POLAR_BASE_URL', 'https://sandbox-api.polar.sh')
  const { workspace } = await import('./polar')
  vi.spyOn(process, 'cwd').mockReturnValue(dir)
  let exchanges = 0
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const { pathname } = new URL(url)
    if (pathname === '/v1/oauth2/token') {
      exchanges++
      expect((init.body as URLSearchParams).get('resource')).toBe(
        'https://sandbox-api.polar.sh/v1/platforms/halfpipe',
      )
      return Response.json({ access_token: 'platform-token', expires_in: 600 })
    }
    const headers = new Headers(init.headers)
    expect(headers.get('Authorization')).toBe('Bearer platform-token')
    expect(headers.get('Polar-Version')).toBe('2027-01')
    const org = headers.get('Polar-Organization')
    if (pathname.startsWith('/v1/organizations/')) {
      expect(org).toBeNull()
      return Response.json({ id: pathname.split('/').at(-1) })
    }
    if (pathname === '/v1/meters/external/halfpipe_api_calls')
      return Response.json({ id: 'meter-' + org })
    expect(pathname).toBe('/v1/events/ingest')
    return Response.json({ inserted: 1 })
  })

  const ids = [randomUUID(), randomUUID()]
  const [a, b] = await Promise.all(ids.map(workspace))
  const meter = DEFAULT_METERS[0]
  for (const org of [a, b]) {
    const [{ id }] = await org.ensureMeters([meter])
    expect(id).toBe('meter-' + org.organization.id)
    await org.ingest('same-customer', [{ meter, timestamp: new Date() }])
  }
  expect(exchanges).toBe(1)
  await a.reset()
  expect((await a.load()).apiLog).toHaveLength(0)
  const { apiLog } = await b.load()
  expect(apiLog).toHaveLength(1)
  expect(apiLog[0].curl).toContain('Polar-Organization: ' + ids[1])
  expect(apiLog[0].curl).not.toContain('platform-token')
})
