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
  let lookups = 0
  let meterLookups = 0
  let reads = 0
  const batches: { org: string | null; size: number }[] = []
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
      lookups++
      expect(org).toBeNull()
      return Response.json({ id: pathname.split('/').at(-1) })
    }
    if (pathname.startsWith('/v1/meters/external/')) {
      meterLookups++
      return Response.json({ id: 'meter-' + org })
    }
    if (pathname.endsWith('/quantities')) {
      reads++
      return Response.json({ total: reads })
    }
    if (pathname === '/v1/events/') {
      reads++
      return Response.json({ items: [] })
    }
    expect(pathname).toBe('/v1/events/ingest')
    const { events } = await new Response(init.body).json()
    if (events[0].external_customer_id === 'invalid') {
      return Response.json({ detail: 'Rejected' }, { status: 422 })
    }
    batches.push({ org, size: events.length })
    return Response.json({ inserted: events.length })
  })

  const ids = [randomUUID(), randomUUID()]
  const [a, b] = await Promise.all(ids.map(workspace))
  const meter = DEFAULT_METERS[0]
  for (const org of [a, b]) {
    const [{ id }] = await org.ensureMeters([meter])
    expect(id).toBe('meter-' + org.organization.id)
    const events = Array.from({ length: 101 }, () => ({
      meter,
      timestamp: new Date(),
    }))
    await org.ingest('live', 'same-customer', events)
    expect(batches.splice(0)).toEqual([
      { org: org.organization.id, size: 100 },
      { org: org.organization.id, size: 1 },
    ])
    await org.ingest('backfill', 'same-customer', events)
    expect(batches.splice(0)).toEqual([{ org: org.organization.id, size: 101 }])
  }
  const secondTab = await workspace(ids[0])
  expect(lookups).toBe(3)
  const event = { meter, timestamp: new Date() }
  await Promise.all([
    a.ingest('live', 'first', [event]),
    secondTab.ingest('live', 'second', [event]),
  ])
  expect(batches).toEqual([{ org: ids[0], size: 2 }])
  const [delivery] = (await a.load()).apiLog
  expect(delivery.curl).toContain('"external_customer_id": "first"')
  expect(delivery.curl).toContain('"external_customer_id": "second"')
  await expect(secondTab.ingest('live', 'invalid', [event])).rejects.toThrow()
  const [failed] = (await a.load()).apiLog
  expect(failed.ok).toBe(false)
  expect(failed.curl).toContain('"external_customer_id": "invalid"')
  const closed = { index: 0, start: new Date(0), end: new Date(1000) }
  const customer = 'same-customer'
  const first = await a.preview(customer, closed, new Date())
  expect(reads).toBe(3)
  expect(await secondTab.preview(customer, closed, new Date())).toEqual(first)
  expect(reads).toBe(3)
  expect(meterLookups).toBe(3)
  await secondTab.getQuantities(customer, closed.start, closed.end)
  expect(reads).toBe(5)
  await a.ingest('backfill', customer, [event])
  await secondTab.preview(customer, closed, new Date())
  expect(reads).toBe(8)
  expect(meterLookups).toBe(3)
  expect(exchanges).toBe(1)
  await a.reset()
  expect((await a.load()).apiLog).toHaveLength(0)
  const { apiLog } = await b.load()
  expect(apiLog).toHaveLength(3)
  expect(apiLog[0].curl).toContain('Polar-Organization: ' + ids[1])
  expect(apiLog[0].curl).not.toContain('platform-token')
})
