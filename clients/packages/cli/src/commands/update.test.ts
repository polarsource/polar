import {
  afterAll,
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  vi,
  test,
} from 'vitest'
import { createHash } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { BunFileSystem } from '@effect/platform-bun'
import { Effect, Layer } from 'effect'
import { downloadAndUpdate, update } from '@/commands/update'
import {
  AgentSetupError,
  type ClientStatus,
  type SkillScope,
  type SkillsStatus,
} from '@/schemas/AgentSetup'
import { AgentSetup } from '@/services/agent-setup/service'
import { getReleaseArchiveName } from '@/services/update'
import {
  type Method,
  Updater,
  UpdaterError,
  standaloneBinary,
} from '@/services/updater'
import type { Progress } from '@/utils/progress'
import { runCli } from '@/utils/test-utils/cli'
import { fakeHttp } from '@/utils/test-utils/http'
import { VERSION } from '@/version'

describe('update command', () => {
  const upgrades: [string, string][] = []
  const fakeUpdater = (
    method: Method | undefined,
    latest = 'v9.9.9',
    failure?: UpdaterError,
  ) =>
    Updater.of({
      detect: Effect.succeed(method),
      binary: Effect.succeed('/installed/polar'),
      latest: Effect.succeed(latest),
      upgrade: (manager, version) => {
        upgrades.push([manager, version])
        return failure ? Effect.fail(failure) : Effect.void
      },
    })
  const setUp: string[] = []
  const fakeAgents = (
    statuses: ReadonlyArray<ClientStatus> = [],
    globalSkills: SkillsStatus['state'] = 'missing',
    failure?: AgentSetupError,
  ) => {
    const skills = (scope: SkillScope, state = globalSkills): SkillsStatus => ({
      scope,
      directory: `/${scope}/.agents/skills`,
      state: scope === 'global' ? state : 'missing',
      skills: ['setup-polar'],
    })
    return AgentSetup.of({
      callingAgent: undefined,
      detect: () => Effect.succeed(statuses),
      settle: Effect.succeed,
      setUp: (status) => {
        if (failure) return Effect.fail(failure)
        setUp.push(status.client)
        return Effect.succeed(status.update)
      },
      skills: (scope) => Effect.succeed(skills(scope)),
      installSkills: (scope) => {
        setUp.push(`skills:${scope}`)
        return Effect.succeed(skills(scope, 'current'))
      },
    })
  }
  const claude: ClientStatus = {
    client: 'claude-code',
    name: 'Claude Code',
    detected: true,
    installed: true,
    version: '0.3.2',
    update: '0.3.3',
  }
  const codex: ClientStatus = {
    client: 'codex',
    name: 'Codex',
    detected: true,
    installed: false,
  }
  const releases =
    'https://api.github.com/repos/polarsource/polar/releases?per_page=100&page=1'
  const runUpdate = (
    args: string[],
    updater: ReturnType<typeof fakeUpdater>,
    http = fakeHttp(),
    agents = fakeAgents(),
  ) => {
    const cli = runCli(update, args)
    const promise = Effect.runPromise(
      cli.effect.pipe(
        Effect.provide(http.layer),
        Effect.provideService(Updater, updater),
        Effect.provideService(AgentSetup, agents),
      ),
    )
    return { cli, promise, http }
  }

  beforeEach(() => {
    upgrades.length = 0
    setUp.length = 0
  })

  test('reports when the standalone binary is already up to date', async () => {
    const http = fakeHttp({
      [releases]: Response.json([
        {
          tag_name: `@polar-sh/cli@${VERSION.slice(1)}`,
          draft: false,
          prerelease: false,
          assets: [],
        },
      ]),
    })
    const { cli, promise } = runUpdate([], fakeUpdater('binary'), http)
    await promise

    expect(cli.output()).toContain('01 / Polar CLI')
    expect(cli.output()).toContain(`up to date · ${VERSION}`)
    expect(cli.output()).not.toContain('Summary')
    expect(cli.output()).not.toContain('Next')
    expect(http.urls()).toEqual([releases])
  })

  test.each([[[]], [['--method', 'binary']]])(
    'refuses to replace the runtime when run from source with %j',
    async (args) => {
      const { cli, promise, http } = runUpdate(args, {
        ...fakeUpdater('binary'),
        binary: standaloneBinary(false, '/opt/homebrew/bin/bun'),
      })

      await expect(promise).rejects.toThrow('this CLI is running from source')
      expect(cli.output()).not.toContain('Polar CLI')
      expect(http.urls()).toEqual([])
    },
  )

  test('updates an npm installation through the package manager', async () => {
    const { cli, promise, http } = runUpdate([], fakeUpdater('npm'))
    await promise

    expect(upgrades).toEqual([['npm', 'v9.9.9']])
    expect(cli.output()).toContain(`${VERSION} → v9.9.9 · updating with npm`)
    expect(cli.output()).not.toContain('Next')
    expect(cli.output()).not.toContain('Coding agents')
    expect(http.urls()).toEqual([])
  })

  test('reports when the npm package is already up to date', async () => {
    const { cli, promise } = runUpdate([], fakeUpdater('pnpm', VERSION))
    await promise

    expect(upgrades).toEqual([])
    expect(cli.output()).toContain(`up to date · ${VERSION}`)
  })

  test('honours --method instead of detecting the installation', async () => {
    const { promise } = runUpdate(['--method', 'bun'], fakeUpdater('npm'))
    await promise

    expect(upgrades).toEqual([['bun', 'v9.9.9']])
  })

  test('asks for --method when the installation cannot be detected', async () => {
    const { promise } = runUpdate([], fakeUpdater(undefined))

    await expect(promise).rejects.toThrow(
      'Could not detect how the CLI was installed. Pass --method',
    )
    expect(upgrades).toEqual([])
  })

  test('leaves coding agents alone without --plugins', async () => {
    const { cli, promise } = runUpdate(
      [],
      fakeUpdater('pnpm', VERSION),
      fakeHttp(),
      fakeAgents([claude], 'outdated'),
    )
    await promise

    expect(setUp).toEqual([])
    expect(cli.output()).not.toContain('Coding agents')
    expect(cli.output()).not.toContain('Next')
  })

  test('updates the plugins and global skills that are already set up', async () => {
    const { cli, promise } = runUpdate(
      ['--plugins'],
      fakeUpdater('pnpm', VERSION),
      fakeHttp(),
      fakeAgents([claude, codex], 'outdated'),
    )
    await promise

    expect(setUp).toEqual(['claude-code', 'skills:global'])
    expect(cli.output()).toContain('02 / Coding agents')
    expect(cli.output()).toContain('updated from 0.3.2 to 0.3.3')
    expect(cli.output()).not.toContain('Codex')
    expect(cli.output()).toContain('updated · ~/.agents/skills')
    expect(cli.output()).toContain('03 / Next')
    expect(cli.output()).toContain('Restart your agent so it loads the update')
    expect(cli.output()).not.toContain('Summary')
  })

  test('sets nothing up that was not there before', async () => {
    const { cli, promise } = runUpdate(
      ['--plugins'],
      fakeUpdater('pnpm', VERSION),
      fakeHttp(),
      fakeAgents([codex]),
    )
    await promise

    expect(setUp).toEqual([])
    expect(cli.output()).toContain('none set up')
    expect(cli.output()).not.toContain('Restart your agent')
  })

  test('waits for a slow agent and still sets up nothing new', async () => {
    const { promise } = runUpdate(
      ['--plugins'],
      fakeUpdater('pnpm', VERSION),
      fakeHttp(),
      {
        ...fakeAgents([
          { ...claude, installed: false, pending: true },
          { ...codex, pending: true },
        ]),
        settle: (status) =>
          Effect.succeed(status.client === 'claude-code' ? claude : codex),
      },
    )
    await promise

    expect(setUp).toEqual(['claude-code'])
  })

  test('reports global skills that could not be checked', async () => {
    const { cli, promise } = runUpdate(
      ['--plugins', '--json'],
      fakeUpdater('pnpm', VERSION),
      fakeHttp(),
      {
        ...fakeAgents(),
        skills: () =>
          Effect.fail(
            new AgentSetupError({
              message: 'Could not fetch the Polar skills from GitHub',
            }),
          ),
      },
    )
    await promise

    expect(setUp).toEqual([])
    expect(JSON.parse(cli.output()).agents).toEqual([
      {
        target: 'skills',
        name: 'Polar skills (global)',
        outcome: 'failed',
        detail: 'Could not fetch the Polar skills from GitHub',
      },
    ])
  })

  test('finishes the CLI update when a plugin update fails', async () => {
    const { cli, promise } = runUpdate(
      ['--plugins', '--json'],
      fakeUpdater('npm'),
      fakeHttp(),
      fakeAgents(
        [claude],
        'current',
        new AgentSetupError({ message: 'plugin update exited with code 1' }),
      ),
    )
    await promise

    expect(upgrades).toEqual([['npm', 'v9.9.9']])
    expect(JSON.parse(cli.output())).toMatchObject({
      updated: true,
      agents: [
        { target: 'claude-code', outcome: 'failed' },
        { target: 'skills', outcome: 'unchanged' },
      ],
    })
  })

  test('surfaces package manager failures', async () => {
    const failure = new UpdaterError({
      message: 'npm install --global @polar-sh/cli@9.9.9 exited with code 1',
    })
    const { promise } = runUpdate([], fakeUpdater('yarn', 'v9.9.9', failure))

    await expect(promise).rejects.toThrow('exited with code 1')
  })
})

describe('downloadAndUpdate', () => {
  const host = { platform: process.platform, arch: process.arch }
  const archiveName = getReleaseArchiveName({ os: 'linux', arch: 'x64' })

  beforeAll(() => {
    Object.defineProperty(process, 'platform', { value: 'linux' })
    Object.defineProperty(process, 'arch', { value: 'x64' })
  })

  afterAll(() => {
    Object.defineProperty(process, 'platform', { value: host.platform })
    Object.defineProperty(process, 'arch', { value: host.arch })
  })
  const archive = new TextEncoder().encode('archive bytes')
  const checksum = createHash('sha256').update(archive).digest('hex')
  let dir: string
  let binaryPath: string

  beforeEach(async () => {
    dir = await mkdtemp(join(tmpdir(), 'polar-test-'))
    binaryPath = join(dir, 'polar')
    await writeFile(binaryPath, 'old binary')
    vi.spyOn(Bun, 'spawn').mockImplementation(((command: string[]) => {
      writeFileSync(join(command.at(-1)!, 'polar'), 'new binary')
      return { exited: Promise.resolve(0), stderr: '' }
    }) as unknown as typeof Bun.spawn)
  })

  afterEach(async () => {
    vi.restoreAllMocks()
    await rm(dir, { recursive: true, force: true })
  })

  test('replaces the binary and reports each step on the version row', async () => {
    const http = fakeHttp({
      [`https://example.test/${archiveName}`]: () => new Response(archive),
      'https://example.test/checksums.txt': () =>
        new Response(`${checksum}  ${archiveName}`),
    })
    const hints: (string | undefined)[] = []
    const progress: Progress = {
      open: () => Effect.void,
      start: (_text, hint) => Effect.sync(() => void hints.push(hint)),
      finish: () => Effect.void,
      fail: () => Effect.void,
      clear: Effect.void,
      close: Effect.void,
    }

    await Effect.runPromise(
      downloadAndUpdate(
        {
          tag_name: '@polar-sh/cli@9.9.9',
          draft: false,
          prerelease: false,
          version: 'v9.9.9',
          assets: [archiveName, 'checksums.txt'].map((name) => ({
            name,
            browser_download_url: `https://example.test/${name}`,
          })),
        },
        'v9.9.9',
        binaryPath,
        progress,
      ).pipe(Effect.provide(Layer.mergeAll(BunFileSystem.layer, http.layer))),
    )

    await expect(readFile(binaryPath, 'utf8')).resolves.toBe('new binary')
    expect(hints).toEqual([
      'downloading v9.9.9',
      'verifying the checksum',
      'extracting',
      'replacing the binary',
    ])
  })
})
