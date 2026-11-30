import { Effect } from 'effect'
import { describe, expect, test } from 'vitest'
import { setup } from '@/commands/agent/setup'
import {
  AgentSetupError,
  type Client,
  type ClientStatus,
  type SkillScope,
  type SkillsStatus,
} from '@/schemas/AgentSetup'
import type { CallingAgent } from '@/services/agent-setup/agents'
import { AgentSetup } from '@/services/agent-setup/service'
import { type RunCliOptions, keys, runCli } from '@/utils/test-utils/cli'

const names: Record<Client, string> = {
  'claude-code': 'Claude Code',
  codex: 'Codex',
  cursor: 'Cursor',
}

const client = (
  id: Client,
  overrides: Partial<ClientStatus> = {},
): ClientStatus => ({
  client: id,
  name: names[id],
  detected: true,
  installed: false,
  ...overrides,
})

interface FakeOptions {
  readonly statuses: ReadonlyArray<ClientStatus>
  readonly callingAgent?: CallingAgent
  readonly skills?: Partial<Record<SkillScope, SkillsStatus['state']>>
  readonly failing?: ReadonlyArray<Client>
  readonly settled?: Partial<Record<Client, ClientStatus>>
}

const run = (
  args: string[],
  {
    statuses,
    callingAgent,
    skills = {},
    failing = [],
    settled = {},
  }: FakeOptions,
  options?: RunCliOptions,
) => {
  const installed: string[] = []
  const skillsStatus = (scope: SkillScope): SkillsStatus => ({
    scope,
    directory: `/${scope}/.agents/skills`,
    state: skills[scope] ?? 'missing',
    skills: ['setup-polar'],
  })
  const service = AgentSetup.of({
    callingAgent,
    detect: (clients) =>
      Effect.succeed(
        clients.map(
          (id) =>
            statuses.find((status) => status.client === id) ??
            client(id, { detected: false }),
        ),
      ),
    settle: (status) => Effect.succeed(settled[status.client] ?? status),
    setUp: (status) => {
      if (failing.includes(status.client)) {
        return Effect.fail(
          new AgentSetupError({
            message: 'plugin install exited with code 1',
            hint: 'network down',
          }),
        )
      }
      installed.push(status.client)
      return Effect.succeed(status.update ?? status.version)
    },
    skills: (scope) => Effect.succeed(skillsStatus(scope)),
    installSkills: (scope) => {
      installed.push(`skills:${scope}`)
      return Effect.succeed({ ...skillsStatus(scope), state: 'current' })
    },
  })
  const cli = runCli(setup, args, options)
  const promise = Effect.runPromise(
    cli.effect.pipe(Effect.provideService(AgentSetup, service)),
  )
  return { ...cli, promise, installed }
}

describe('agent setup', () => {
  test('--status reports clients and installed skills without changes', async () => {
    const cli = run(['--status', '--json'], {
      statuses: [
        client('claude-code', { installed: true, version: '0.1.0' }),
        client('codex', { problem: 'Update Codex.' }),
      ],
      skills: { project: 'outdated' },
    })
    await cli.promise

    expect(JSON.parse(cli.output())).toEqual({
      clients: [
        client('claude-code', { installed: true, version: '0.1.0' }),
        client('codex', { problem: 'Update Codex.' }),
        client('cursor', { detected: false }),
      ],
      skills: [
        {
          scope: 'project',
          directory: '/project/.agents/skills',
          state: 'outdated',
          skills: ['setup-polar'],
        },
      ],
      steps: [],
    })
    expect(cli.installed).toEqual([])
  })

  test('--confirm sets up every detected client and skips the ones already set up', async () => {
    const cli = run(['--confirm'], {
      statuses: [
        client('claude-code', { installed: true }),
        client('codex'),
        client('cursor'),
      ],
    })
    await cli.promise

    expect(cli.installed).toEqual(['codex', 'cursor'])
    expect(cli.output()).toMatch(/Claude Code\s+already set up/)
    expect(cli.output()).toMatch(/Codex\s+set up/)
    expect(cli.output()).toMatch(/Cursor\s+set up/)
    expect(cli.output()).toContain('1. Restart your agent so it loads Polar')
    expect(cli.output()).toContain('2. Ask it for what you need')
    expect(cli.output()).toContain('"Help me get started with Polar"')
    expect(cli.output()).toContain('"What was my revenue last month?"')
  })

  test('still suggests what to ask when everything was already set up', async () => {
    const cli = run(['--confirm'], {
      statuses: [client('claude-code', { installed: true })],
    })
    await cli.promise

    expect(cli.installed).toEqual([])
    expect(cli.output()).toContain('  Ask your agent for what you need')
    expect(cli.output()).toContain('"Help me get started with Polar"')
    expect(cli.output()).not.toContain('Restart your agent')
  })

  test('leaves an agent that is still being checked unticked, and waits for it when chosen', async () => {
    const slow = client('codex', { pending: true })
    const asked = run(
      [],
      { statuses: [client('claude-code'), slow] },
      { interactive: true, input: [keys.enter] },
    )
    await asked.promise

    expect(asked.terminal()).toContain('○ Codex')
    expect(asked.output()).toContain('still refreshing its plugin catalog')
    expect(asked.installed).toEqual(['claude-code'])

    const confirmed = run(['--confirm', '--json'], {
      statuses: [slow],
      settled: {
        codex: client('codex', { installed: true, version: '0.3.0' }),
      },
    })
    await confirmed.promise

    expect(confirmed.installed).toEqual([])
    expect(JSON.parse(confirmed.output()).steps).toEqual([
      { target: 'codex', name: 'Codex', outcome: 'unchanged' },
    ])
  })

  test('only sets up the agent it runs inside', async () => {
    const cli = run(
      [],
      {
        statuses: [client('claude-code'), client('codex')],
        callingAgent: { id: 'codex', name: 'Codex' },
      },
      { interactive: true },
    )
    await cli.promise

    expect(cli.installed).toEqual(['codex'])
    expect(cli.output()).toContain('Running inside Codex')
  })

  test('installs project skills for an agent without a Polar plugin', async () => {
    const cli = run(['--json'], {
      statuses: [client('claude-code')],
      callingAgent: { id: 'opencode', name: 'OpenCode' },
    })
    await cli.promise

    expect(cli.installed).toEqual(['skills:project'])
    expect(JSON.parse(cli.output()).steps).toEqual([
      {
        target: 'skills',
        name: 'Polar skills (project)',
        outcome: 'installed',
        detail: '/project/.agents/skills',
      },
    ])
  })

  test('fails when --client names an agent that is not installed', async () => {
    const cli = run(['--client', 'cursor'], { statuses: [] })

    await expect(cli.promise).rejects.toThrow(
      'Cursor was not found on this machine',
    )
  })

  test('fails inside a supported agent that is not installed, instead of setting up the others', async () => {
    const cli = run([], {
      statuses: [client('claude-code'), client('cursor')],
      callingAgent: { id: 'codex', name: 'Codex' },
    })

    await expect(cli.promise).rejects.toThrow(
      'Running inside Codex, but Codex was not found on this machine',
    )
    expect(cli.installed).toEqual([])
  })

  test('needs --confirm to set up every agent with --json in a terminal', async () => {
    const cli = run(
      ['--json'],
      { statuses: [client('codex')] },
      {
        interactive: true,
      },
    )

    await expect(cli.promise).rejects.toThrow('Choose what to set up')
    expect(cli.installed).toEqual([])
  })

  test('reports a failed client, keeps going and exits non-zero', async () => {
    const cli = run(['--confirm'], {
      statuses: [
        client('claude-code', { problem: 'Update Claude Code.' }),
        client('codex'),
        client('cursor'),
      ],
      failing: ['codex'],
    })

    await expect(cli.promise).rejects.toThrow(
      'Could not set up Claude Code, Codex',
    )
    expect(cli.installed).toEqual(['cursor'])
    expect(cli.output()).toContain(
      'plugin install exited with code 1: network down',
    )
    expect(cli.output()).toMatch(/Cursor\s+set up/)
    expect(cli.output()).toMatch(/Claude Code\s+✖ Update Claude Code\./)
  })

  test('asks what to set up, preselecting the clients that are missing', async () => {
    const cli = run(
      [],
      {
        statuses: [client('claude-code', { installed: true }), client('codex')],
      },
      { interactive: true, input: [keys.enter] },
    )
    await cli.promise

    expect(cli.terminal()).toContain('What should be set up for Polar?')
    expect(cli.output()).toContain(
      'none installed in .agents/skills or ~/.agents/skills',
    )
    expect(cli.installed).toEqual(['codex'])
  })

  test('preselects a client whose plugin has an update and says what changed', async () => {
    const cli = run(
      [],
      {
        statuses: [
          client('claude-code', {
            installed: true,
            version: '0.2.2',
            update: '0.3.0',
          }),
          client('codex', { installed: true, version: '0.3.0' }),
        ],
      },
      { interactive: true, input: [keys.enter] },
    )
    await cli.promise

    expect(cli.terminal()).toContain('◉ Claude Code')
    expect(cli.terminal()).toContain('○ Codex')
    expect(cli.installed).toEqual(['claude-code'])
    expect(cli.output()).toContain('updated from 0.2.2 to 0.3.0')
  })

  test('--confirm updates a plugin with an update and reports it', async () => {
    const cli = run(['--confirm', '--json'], {
      statuses: [
        client('claude-code', {
          installed: true,
          version: '0.2.2',
          update: '0.3.0',
        }),
      ],
    })
    await cli.promise

    expect(cli.installed).toEqual(['claude-code'])
    expect(JSON.parse(cli.output()).steps).toEqual([
      {
        target: 'claude-code',
        name: 'Claude Code',
        outcome: 'updated',
        detail: 'updated from 0.2.2 to 0.3.0',
      },
    ])
  })

  test('--status shows an available plugin update', async () => {
    const cli = run(['--status'], {
      statuses: [
        client('claude-code', {
          installed: true,
          version: '0.2.2',
          update: '0.3.0',
        }),
      ],
    })
    await cli.promise

    expect(cli.output()).toContain('plugin 0.2.2')
    expect(cli.output()).toContain('0.3.0 available')
    expect(cli.output()).toContain('to set up or update them')
    expect(cli.installed).toEqual([])
  })

  test('preselects outdated skills so a re-run updates them', async () => {
    const cli = run(
      [],
      {
        statuses: [client('claude-code', { installed: true })],
        skills: { project: 'outdated', global: 'current' },
      },
      { interactive: true, input: [keys.enter] },
    )
    await cli.promise

    expect(cli.output()).toContain('project out of date, global up to date')
    expect(cli.terminal()).toContain('◉ Polar skills (project)')
    expect(cli.terminal()).toContain('○ Polar skills (global)')
    expect(cli.installed).toEqual(['skills:project'])
  })
})
