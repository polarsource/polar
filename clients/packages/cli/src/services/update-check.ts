import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { Effect } from 'effect'
import { VERSION } from '@/version'
import { getLatestRelease, isNewerVersion } from '@/services/github-releases'

const DAY_MS = 24 * 60 * 60 * 1000
const CHECK_INTERVAL_MS = DAY_MS
const NOTICE_INTERVAL_MS = DAY_MS

interface UpdateCheckState {
  lastChecked: string
  latestVersion: string
  notifiedAt?: string
}

interface UpdateCheckOptions {
  home?: string
  now?: number
}

const stateFile = (home: string) => join(home, '.polar', 'update-check.json')

const readState = (file: string): UpdateCheckState | undefined => {
  try {
    return existsSync(file)
      ? JSON.parse(readFileSync(file, 'utf-8'))
      : undefined
  } catch {
    return undefined
  }
}

const writeState = (file: string, state: UpdateCheckState) => {
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, JSON.stringify(state, null, 2))
}

const within = (since: string | undefined, span: number, now: number) =>
  typeof since === 'string' && now - new Date(since).getTime() < span

export const dueNotice = ({
  home = homedir(),
  now = Date.now(),
}: UpdateCheckOptions = {}): string | undefined => {
  try {
    const state = readState(stateFile(home))
    if (state === undefined || !isNewerVersion(state.latestVersion, VERSION)) {
      return undefined
    }
    return within(state.notifiedAt, NOTICE_INTERVAL_MS, now)
      ? undefined
      : state.latestVersion
  } catch {
    return undefined
  }
}

export const recordNotice = ({
  home = homedir(),
  now = Date.now(),
}: UpdateCheckOptions = {}) => {
  try {
    const file = stateFile(home)
    const state = readState(file)
    if (state === undefined) return
    writeState(file, { ...state, notifiedAt: new Date(now).toISOString() })
  } catch {
    return
  }
}

export const checkForUpdate = ({
  home = homedir(),
  now = Date.now(),
}: UpdateCheckOptions = {}) =>
  Effect.gen(function* () {
    const file = stateFile(home)
    if (within(readState(file)?.lastChecked, CHECK_INTERVAL_MS, now)) return
    const release = yield* getLatestRelease
    const notifiedAt = readState(file)?.notifiedAt
    yield* Effect.try(() =>
      writeState(file, {
        lastChecked: new Date(now).toISOString(),
        latestVersion: release.version,
        ...(notifiedAt === undefined ? {} : { notifiedAt }),
      }),
    )
  }).pipe(Effect.ignore)
