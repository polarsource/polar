import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import type {} from '@/cli'
import { VERSION } from '@/version'

const NOTICE = 'A new version of the Polar CLI is available'
const FROM_SOURCE = 'this CLI is running from source'

describe('polar', () => {
  let home: string

  beforeEach(async () => {
    home = await mkdtemp(join(tmpdir(), 'polar-test-'))
    await mkdir(join(home, '.polar'))
    await writeFile(
      join(home, '.polar', 'update-check.json'),
      JSON.stringify({
        lastChecked: new Date().toISOString(),
        latestVersion: 'v99.0.0',
      }),
    )
  })

  afterEach(() => rm(home, { recursive: true, force: true }))

  const run = async (...args: string[]) => {
    const child = Bun.spawn(
      [
        process.execPath,
        '--no-env-file',
        join(import.meta.dirname, 'cli.ts'),
        ...args,
      ],
      {
        env: {
          ...process.env,
          HOME: home,
          USERPROFILE: home,
          DO_NOT_TRACK: '1',
          NO_COLOR: '1',
          FORCE_COLOR: undefined,
        },
        stdout: 'pipe',
        stderr: 'pipe',
      },
    )
    const [stdout, stderr, exitCode] = await Promise.all([
      new Response(child.stdout).text(),
      new Response(child.stderr).text(),
      child.exited,
    ])
    return { stdout, stderr, exitCode }
  }

  test('prints the update notice on stderr and keeps stdout for the result', async () => {
    const { stdout, stderr, exitCode } = await run('--version')

    expect(stdout).toBe(`polar ${VERSION}\n`)
    expect(stderr).toContain(`${VERSION} → v99.0.0`)
    expect(exitCode).toBe(0)
  })

  test('prints the update notice once a day', async () => {
    expect((await run('--version')).stderr).toContain(NOTICE)
    expect((await run('--version')).stderr).toBe('')
  })

  test('prints no update notice with --json', async () => {
    expect((await run('--version', '--json')).stderr).toBe('')
  })

  test('prints no update notice for polar update', async () => {
    expect((await run('update')).stderr).not.toContain(NOTICE)
  })

  test('prints the update notice for other commands named update', async () => {
    const { stderr } = await run('products', 'update', '--help')

    expect(stderr).toContain(NOTICE)
  })

  test('reports a failure on stderr and exits with 1', async () => {
    const { stdout, stderr, exitCode } = await run('update')

    expect(stdout).toBe('')
    expect(stderr).toContain(FROM_SOURCE)
    expect(exitCode).toBe(1)
  })

  test('reports a failure as JSON with --json', async () => {
    const { stderr, exitCode } = await run('update', '--json')

    expect(JSON.parse(stderr)).toMatchObject({ error: 'UpdaterError' })
    expect(exitCode).toBe(1)
  })
})
