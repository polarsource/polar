import { describe, expect, test, vi } from 'vitest'
import { Cause, Effect, Exit } from 'effect'
import { draft as draftCommand } from '@/commands/config/draft'
import { formatProblems } from '@/utils/billing-config/problems'
import {
  type AppliedEntry,
  type ApplyResult,
  BillingConfigError,
  type Catalog,
  type ConfigIssue,
  type LoadedConfig,
  type PlanResult,
} from '@/schemas/BillingConfig'
import { Auth } from '@/services/auth'
import type { CatalogOptions } from '@/services/billing-config/api'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { keys, runCli, stripAnsi } from '@/utils/test-utils/cli'
import { fakeAuth, fakeOrganizations } from '@/utils/test-utils/services'

const source = [
  '{',
  '  "meters": [',
  '    { "external_id": "tool-calls", "unit": 7 }',
  '  ]',
  '}',
].join('\n')

const config: LoadedConfig = {
  file: 'polar.json',
  source,
  input: JSON.parse(source),
  generated: false,
}

const location = { line: 3, column: 5, length: 1 }

describe('formatProblems', () => {
  test('titles missing keys, unknown keys, locked fields and value errors', () => {
    const issues: ConfigIssue[] = [
      {
        severity: 'error',
        code: 'missing',
        path: 'meters.0.name',
        message: 'Field required',
        location,
      },
      {
        severity: 'error',
        code: 'extra_forbidden',
        path: 'meters.0.lable',
        message: 'Extra inputs are not permitted',
        location,
      },
      {
        severity: 'error',
        code: 'extra_forbidden',
        path: 'meter',
        message: 'Extra inputs are not permitted',
        location,
      },
      {
        severity: 'error',
        code: 'meter_locked',
        path: 'meters.0.filter',
        message:
          "This field can't be updated because the meter is already aggregating events.",
        location,
      },
      {
        severity: 'error',
        code: 'value_error',
        path: 'meters',
        message: 'Value error, Duplicate external_id values: x.',
        location,
      },
      {
        severity: 'error',
        code: 'duplicate_external_id',
        path: 'meters.1.external_id',
        message: 'Duplicate external_id.',
        got: '"x"',
        location,
      },
      {
        severity: 'error',
        code: 'enum',
        path: 'meters.0.unit',
        message: "Input should be 'scalar', 'token' or 'custom'",
        got: '7',
      },
    ]
    const output = stripAnsi(formatProblems(config, issues))
    expect(output).toContain('Error: Missing "name" in meters.0')
    expect(output).toContain('╰── "name" should be set here')
    expect(output).toContain('Error: Unknown key "lable" in meters.0')
    expect(output).toContain('Error: Unknown section "meter"')
    expect(output).toContain('Error: Cannot change "filter" of meters.0')
    expect(output).toContain('╰── the meter is already aggregating events')
    expect(output).toContain('Error: Duplicate external_id values: x.')
    expect(output).toContain('Error: Duplicate external_id "x"')
    expect(output).toContain('╰── already used by another entry')
    expect(output).toContain('Error: Invalid value for "unit" at meters.0.unit')
    expect(output).toContain('help: Got 7.')
  })
})

const acme = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox' as const,
}

const created: AppliedEntry = {
  section: 'meters',
  id: 'tool-calls',
  action: 'created',
  diff: [],
}
const kept: AppliedEntry = {
  section: 'meters',
  id: 'tokens',
  action: 'unchanged',
  diff: [],
}

const run = async (
  plan: PlanResult,
  result: ApplyResult,
  args: ReadonlyArray<string> = [],
  options: Parameters<typeof runCli>[2] = {},
  draft: { catalog: Catalog; plan: PlanResult } | 'unavailable' | null = null,
) => {
  const drafted = draft === 'unavailable' ? null : draft
  const planned = vi.fn(
    (_config: LoadedConfig, _organization: unknown, options?: CatalogOptions) =>
      Effect.succeed(
        drafted !== null && options?.catalogId === drafted.catalog.id
          ? drafted.plan
          : plan,
      ),
  )
  const applied = vi.fn(
    (
      _config: LoadedConfig,
      _organization: unknown,
      _options?: CatalogOptions,
    ) => Effect.succeed(result),
  )
  const cli = runCli(draftCommand, ['polar.json', ...args], options)
  const exit = await Effect.runPromiseExit(
    cli.effect.pipe(
      Effect.provideService(
        BillingConfig,
        BillingConfig.of({
          reset: () => Effect.die('unused'),
          generate: () => Effect.die('unused'),
          load: () => Effect.succeed(config),
          plan: planned,
          apply: applied,
          init: () => Effect.die('unused'),
          install: () => Effect.die('unused'),
          disable: () => Effect.die('unused'),
          deprecations: () => Effect.die('unused'),
          prune: () => Effect.die('unused'),
          catalogs: () =>
            draft === 'unavailable'
              ? Effect.fail(
                  new BillingConfigError({
                    message: 'You do not have access to Acme',
                  }),
                )
              : Effect.succeed({ live: null, draft: drafted?.catalog ?? null }),
          publish: () => Effect.die('unused'),
          reviewMigration: () => Effect.die('unused'),
          previewMigration: () => Effect.die('unused'),
          migrate: () => Effect.die('unused'),
          migrations: () => Effect.die('unused'),
        }),
      ),
      Effect.provideService(Auth, fakeAuth().auth),
      Effect.provideService(
        Organizations,
        fakeOrganizations({
          items: [acme],
          selected: { id: acme.id, environment: acme.environment },
        }).organizations,
      ),
    ),
  )
  return {
    output: stripAnsi(cli.output()),
    terminal: stripAnsi(cli.terminal()),
    failed: Exit.isFailure(exit),
    applied: applied.mock.calls.length,
    names: [...planned.mock.calls, ...applied.mock.calls].map(
      ([, , options]) => options?.name,
    ),
    exit,
  }
}

const message = (exit: Exit.Exit<unknown, unknown>) => {
  if (!Exit.isFailure(exit)) return undefined
  const error = Cause.squash(exit.cause)
  return error instanceof BillingConfigError ? error.message : String(error)
}

describe('polar config draft', () => {
  test('applies with --confirm and reports what was applied', async () => {
    const { output, failed, applied } = await run(
      { entries: [created, kept], issues: [] },
      { status: 'applied', entries: [created, kept] },
      ['--confirm'],
    )
    expect(failed).toBe(false)
    expect(applied).toBe(1)
    expect(output).toMatch(
      /╯\n\n {2}03 \/ Summary\n {2}╭─+╮\n *│ {2}Organization {2}Acme *│\n *│ {2}Environment {3}sandbox *│\n *│ {2}File {10}polar\.json *│\n *│ {2}Changes {7}0 to change, 1 to add, 1 unchanged *│\n *│ {2}Issues {8}none *│\n {2}╰─+╯\n\n {2}04 \/ Draft\n/,
    )
    expect(output).toMatch(
      /│ {2}\+ tool-calls *│\n *│ {6}events {7}all events *│\n *│ {6}aggregation {2}count *│/,
    )
    expect(output).toContain(
      'polar.json saved to Acme (sandbox): 2 entries (1 created, 0 updated, 1 unchanged)',
    )
    expect(output).toMatch(
      /╯\n\n {2}04 \/ Draft\n {2}╭─+╮\n {2}│ {2}Saving 1 change \(\d+ms\) *│\n {2}╰─+╯\n {2}polar\.json saved to Acme/,
    )
  })

  test('points at publish when products or benefits went to the draft', async () => {
    const { output } = await run(
      { entries: [created], issues: [] },
      {
        status: 'applied',
        entries: [created],
        draft: { id: 'cat-draft', name: null },
      },
      ['--confirm'],
    )
    expect(output).toContain(
      'Products, benefits, meters and settings are saved to the draft catalog.',
    )
    expect(output).toContain('Run polar config publish to make it live.')
  })

  test('does not point at publish when only meters changed', async () => {
    const { output } = await run(
      { entries: [created], issues: [] },
      { status: 'applied', entries: [created] },
      ['--confirm'],
    )
    expect(output).not.toContain('polar config publish')
  })

  test('plans and applies with --name as the catalog version name', async () => {
    const result = { status: 'applied', entries: [created] } as const
    const plan = { entries: [created], issues: [] }
    expect((await run(plan, result, ['--confirm'])).names).toEqual([
      undefined,
      undefined,
    ])
    expect(
      (await run(plan, result, ['--confirm', '--name', 'Spring launch'])).names,
    ).toEqual(['Spring launch', 'Spring launch'])
  })

  test.each(['-c', '--aladåb'])(
    'also skips the question with %s',
    async (flag) => {
      const { failed, applied } = await run(
        { entries: [created], issues: [] },
        { status: 'applied', entries: [created] },
        [flag],
      )
      expect(failed).toBe(false)
      expect(applied).toBe(1)
    },
  )

  test('asks before applying and stops when declined', async () => {
    const { output, terminal, applied, exit } = await run(
      { entries: [created], issues: [] },
      { status: 'applied', entries: [created] },
      [],
      { interactive: true, input: [...keys.type('n'), keys.enter] },
    )
    expect(applied).toBe(0)
    expect(output).toContain('+ tool-calls')
    expect(terminal).toContain('y to save  n to cancel')
    expect(message(exit)).toBe('Draft cancelled, nothing changed')
  })

  test('applies when confirmed', async () => {
    const { failed, applied, output } = await run(
      { entries: [created], issues: [] },
      { status: 'applied', entries: [created] },
      [],
      { interactive: true, input: [...keys.type('y'), keys.enter] },
    )
    expect(failed).toBe(false)
    expect(applied).toBe(1)
    expect(output).toContain('polar.json saved to Acme (sandbox): 1 entry')
  })

  test('needs --confirm when there is no terminal to ask', async () => {
    const { output, terminal, applied, exit } = await run(
      { entries: [created], issues: [] },
      { status: 'applied', entries: [created] },
    )
    expect(applied).toBe(0)
    expect(terminal).not.toContain('y to save')
    expect(output).toContain('+ tool-calls')
    expect(message(exit)).toBe(
      'Confirmation needed to save the draft of Acme (sandbox)',
    )
  })

  test('does nothing when the config is already applied', async () => {
    const { output, failed, applied } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
    )
    expect(failed).toBe(false)
    expect(applied).toBe(0)
    expect(output).toContain('Acme (sandbox) is up to date, nothing to change')
  })

  const reverted: AppliedEntry = {
    section: 'meters',
    id: 'tool-calls',
    action: 'updated',
    diff: [{ field: 'name', before: 'Calls', after: 'Tool calls' }],
  }
  const drafted = {
    catalog: { id: 'cat-draft', name: null },
    plan: { entries: [reverted], issues: [] },
  }

  test('stops when the draft holds a change the file does not have', async () => {
    const { output, failed, applied, exit } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
      ['--confirm'],
      {},
      drafted,
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(output).toContain('Conflict with the draft on Polar')
    expect(output).toContain(
      "The draft on Polar has changes your local polar.json doesn't have:",
    )
    expect(output).toMatch(
      /│ {2}~ tool-calls *│\n *│ {6}name {2}"Tool calls" → "Calls" *│/,
    )
    expect(output).toContain(
      'Run polar config reset to replace polar.json with the draft.',
    )
    expect(output).toContain(
      'Run polar config draft --force to replace the draft with polar.json.',
    )
    expect(message(exit)).toBe(
      'The draft of Acme (sandbox) has changes that are not in polar.json',
    )
  })

  test('stops for a drafted change even when the file has changes of its own', async () => {
    const own: AppliedEntry = {
      section: 'products',
      id: 'pro',
      action: 'updated',
      diff: [{ field: 'name', before: 'Pro', after: 'Pro plan' }],
    }
    const { failed, applied, output } = await run(
      { entries: [own, kept], issues: [] },
      { status: 'applied', entries: [own, kept] },
      ['--confirm'],
      {},
      {
        catalog: { id: 'cat-draft', name: null },
        plan: { entries: [own, reverted], issues: [] },
      },
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(output).toMatch(
      /│ {2}~ tool-calls *│\n *│ {6}name {2}"Tool calls" → "Calls" *│/,
    )
    expect(output).not.toContain('products pro')
  })

  test('does not save when the file cannot be compared with the draft', async () => {
    const own: AppliedEntry = {
      section: 'products',
      id: 'pro',
      action: 'updated',
      diff: [{ field: 'name', before: 'Pro', after: 'Pro plan' }],
    }
    const { failed, applied, output } = await run(
      { entries: [own, kept], issues: [] },
      { status: 'applied', entries: [own, kept] },
      ['--confirm'],
      {},
      {
        catalog: { id: 'cat-draft', name: null },
        plan: {
          entries: [],
          issues: [
            {
              severity: 'error',
              code: 'meter_locked',
              path: 'meters.0.filter',
              message: 'Locked',
              location,
            },
          ],
        },
      },
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(output).toContain('Error:')
  })

  test('reports the conflict in --json output', async () => {
    const { output, failed, applied } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
      ['--confirm', '--json'],
      {},
      drafted,
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(JSON.parse(output)).toEqual({
      file: 'polar.json',
      organization: acme,
      status: 'conflict',
      conflicts: [
        {
          section: 'meters',
          id: 'tool-calls',
          action: 'updated',
          diff: [{ field: 'name', before: 'Tool calls', after: 'Calls' }],
        },
      ],
    })
  })

  test('discards the drafted change with --force', async () => {
    const { output, failed, applied } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
      ['--confirm', '--force'],
      {},
      drafted,
    )
    expect(failed).toBe(false)
    expect(applied).toBe(1)
    expect(output).toContain('Discarding from the draft')
    expect(output).toContain('~ tool-calls')
    expect(output).toContain('"Calls" → "Tool calls"')
    expect(output).toContain(
      'Changes that are no longer in polar.json were removed from the draft of Acme (sandbox)',
    )
    expect(output).not.toContain('nothing to change')
  })

  test('does nothing when the draft already matches the file', async () => {
    const { output, applied } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
      [],
      {},
      {
        catalog: { id: 'cat-draft', name: null },
        plan: { entries: [kept], issues: [] },
      },
    )
    expect(applied).toBe(0)
    expect(output).toContain('Acme (sandbox) is up to date, nothing to change')
  })

  test('fails when it cannot tell whether a draft exists', async () => {
    const { failed, applied, exit } = await run(
      { entries: [kept], issues: [] },
      { status: 'applied', entries: [kept] },
      ['--confirm'],
      {},
      'unavailable',
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(message(exit)).toBe('You do not have access to Acme')
  })

  test('still shows warnings when nothing changed', async () => {
    const warning: ConfigIssue = {
      severity: 'warning',
      code: 'unknown_event',
      path: 'meters.0.filter.clauses.0.value',
      message: 'No events with this name have been received yet.',
      got: '"tool_call"',
      location,
    }
    const { output, failed, applied } = await run(
      { entries: [kept], issues: [warning] },
      { status: 'applied', entries: [kept] },
    )
    expect(failed).toBe(false)
    expect(applied).toBe(0)
    expect(output).toContain(
      'Warning: No events named "tool_call" have been received yet',
    )
    expect(output).toContain('Acme (sandbox) is up to date, nothing to change')
  })

  test.each([
    ['nothing changed', [kept], []],
    ['changes were applied', [created], ['--confirm']],
  ])(
    'includes plan warnings in --json output when %s',
    async (_, entries, args) => {
      const warning: ConfigIssue = {
        severity: 'warning',
        code: 'unknown_event',
        path: 'meters.0.filter.clauses.0.value',
        message: 'No events with this name have been received yet.',
        got: '"tool_call"',
        location,
      }
      const { output, failed } = await run(
        { entries, issues: [warning] },
        { status: 'applied', entries },
        [...args, '--json'],
      )
      expect(failed).toBe(false)
      expect(JSON.parse(output)).toMatchObject({
        file: 'polar.json',
        status: 'applied',
        issues: [{ severity: 'warning', code: 'unknown_event' }],
      })
    },
  )

  test('fails and shows the problems when the plan has errors', async () => {
    const issues: ConfigIssue[] = [
      {
        severity: 'error',
        code: 'meter_locked',
        path: 'meters.0.filter',
        message: 'Locked',
        location,
      },
    ]
    const { output, failed, applied } = await run(
      { entries: [created], issues },
      { status: 'rejected', issues },
      ['--confirm'],
    )
    expect(failed).toBe(true)
    expect(applied).toBe(0)
    expect(output).toContain('Error: Cannot change "filter" of meters.0')
    expect(output).toContain('Issues        1 error')
    expect(output).toContain('Fix the error above')
    expect(output).not.toContain('saved to Acme')
  })
})
