import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Effect } from 'effect'
import {
  type NoticeContext,
  checkForUpdate,
  dueNotice,
  mayNotify,
  recordNotice,
} from '@/services/update-check'
import { fakeHttp } from '@/utils/test-utils/http'
import { VERSION } from '@/version'

const releasesUrl =
  'https://api.github.com/repos/polarsource/polar/releases?per_page=100&page=1'

let home: string
let http: ReturnType<typeof fakeHttp>

const stateFile = () => join(home, '.polar', 'update-check.json')

const writeState = async (state: unknown) => {
  await mkdir(join(home, '.polar'), { recursive: true })
  await writeFile(
    stateFile(),
    typeof state === 'string' ? state : JSON.stringify(state),
  )
}

const release = (version: string, published_at?: string) => () =>
  Response.json([
    {
      tag_name: `@polar-sh/cli@${version}`,
      draft: false,
      prerelease: false,
      ...(published_at ? { published_at } : {}),
      assets: [],
    },
  ])

const HOUR = 60 * 60 * 1000
const ago = (milliseconds: number) =>
  new Date(Date.now() - milliseconds).toISOString()

const check = () =>
  Effect.runPromise(checkForUpdate({ home }).pipe(Effect.provide(http.layer)))

beforeEach(async () => {
  home = await mkdtemp(join(tmpdir(), 'polar-home-'))
  http = fakeHttp()
})

afterEach(async () => {
  await rm(home, { recursive: true, force: true })
})

describe('mayNotify', () => {
  const person: NoticeContext = {
    args: ['config', 'validate'],
    release: true,
    terminal: true,
    json: false,
    ci: false,
    agent: false,
    optOut: undefined,
  }

  test('allows the notice for a person at a terminal', () => {
    expect(mayNotify(person)).toBe(true)
  })

  test.each<[string, Partial<NoticeContext>]>([
    ['a build from source', { release: false }],
    ['piped output', { terminal: false }],
    ['--json', { json: true }],
    ['CI', { ci: true }],
    ['a coding agent', { agent: true }],
    ['POLAR_NO_UPDATE_NOTIFIER', { optOut: '1' }],
    ['polar update itself', { args: ['update'] }],
    ['shell completions', { args: ['--completions', 'zsh'] }],
  ])('stays quiet for %s', (_name, change) => {
    expect(mayNotify({ ...person, ...change })).toBe(false)
  })
})

describe('dueNotice', () => {
  test('finds nothing without a cached check', () => {
    expect(dueNotice({ home })).toBeUndefined()
  })

  test('returns a newer cached release', async () => {
    await writeState({ lastChecked: ago(0), latestVersion: 'v99.0.0' })
    expect(dueNotice({ home })).toBe('v99.0.0')
  })

  test('finds nothing when the cached release is not newer', async () => {
    await writeState({ lastChecked: ago(0), latestVersion: VERSION })
    expect(dueNotice({ home })).toBeUndefined()
  })

  test('waits until a release has been out for an hour', async () => {
    await writeState({
      lastChecked: ago(0),
      latestVersion: 'v99.0.0',
      publishedAt: ago(HOUR / 2),
    })
    expect(dueNotice({ home })).toBeUndefined()
    expect(dueNotice({ home, now: Date.now() + HOUR })).toBe('v99.0.0')
  })

  test('shows the notice once a day', async () => {
    await writeState({ lastChecked: ago(0), latestVersion: 'v99.0.0' })
    recordNotice({ home })

    expect(dueNotice({ home })).toBeUndefined()
    expect(dueNotice({ home, now: Date.now() + 25 * HOUR })).toBe('v99.0.0')
  })

  test('ignores a corrupt cache', async () => {
    await writeState('not json')
    expect(dueNotice({ home })).toBeUndefined()
    recordNotice({ home })
    expect(await readFile(stateFile(), 'utf8')).toBe('not json')
  })
})

describe('checkForUpdate', () => {
  test('fetches and caches the latest release', async () => {
    http.routes[releasesUrl] = release('9.9.9')
    await check()

    const state = JSON.parse(await readFile(stateFile(), 'utf8'))
    expect(state.latestVersion).toBe('v9.9.9')
    expect(Date.now() - new Date(state.lastChecked).getTime()).toBeLessThan(
      60_000,
    )
  })

  test('skips the check when it ran recently', async () => {
    await writeState({
      lastChecked: new Date().toISOString(),
      latestVersion: 'v1.0.0',
    })
    await check()

    expect(http.requests).toHaveLength(0)
  })

  test('re-checks once the cache is a day old', async () => {
    await writeState({
      lastChecked: new Date(Date.now() - 25 * 60 * 60 * 1000).toISOString(),
      latestVersion: 'v1.0.0',
    })
    http.routes[releasesUrl] = release('2.0.0')
    await check()

    expect(JSON.parse(await readFile(stateFile(), 'utf8')).latestVersion).toBe(
      'v2.0.0',
    )
  })

  test('re-checks when the cache is corrupt', async () => {
    await writeState('not json')
    http.routes[releasesUrl] = release('2.0.0')
    await check()

    expect(http.requests).toHaveLength(1)
  })

  test('leaves no cache behind when the check fails', async () => {
    http.routes[releasesUrl] = () => {
      throw new Error('offline')
    }
    await check()

    expect(http.requests).toHaveLength(1)
    expect(existsSync(stateFile())).toBe(false)
  })

  test('caches when the release was published and keeps the last notice', async () => {
    const notifiedAt = ago(2 * HOUR)
    await writeState({
      lastChecked: ago(25 * HOUR),
      latestVersion: 'v1.0.0',
      notifiedAt,
    })
    http.routes[releasesUrl] = release('2.0.0', '2026-11-30T12:00:00Z')
    await check()

    expect(JSON.parse(await readFile(stateFile(), 'utf8'))).toMatchObject({
      latestVersion: 'v2.0.0',
      publishedAt: '2026-11-30T12:00:00Z',
      notifiedAt,
    })
  })
})
