import {
  type InitKept,
  type InitOutput,
  type InitRequired,
  type InitWritten,
} from '@/schemas/BillingConfig'
import { SKIP_REASONS } from '@/utils/billing-config/catalog'
import { configCommand } from '@/utils/billing-config/command'
import { tally } from '@/utils/billing-config/entries'
import { plural } from '@/utils/billing-config/problems'
import { heading, section } from '@/utils/sections'
import * as ui from '@/utils/ui'

export const packageOf = (command: ReadonlyArray<string>) => command.at(-1)!

const imported = ({ imported }: Pick<InitWritten, 'imported'>) =>
  imported.meters + imported.benefits + imported.products

type Finished = InitWritten | InitKept
type Outcome = Omit<InitWritten, 'next'> | Omit<InitKept, 'next'>

interface Style {
  readonly command: (text: string) => string
  readonly file: (text: string) => string
}

const PLAIN: Style = { command: (text) => text, file: (text) => text }
const HIGHLIGHTED: Style = { command: ui.command, file: ui.bold }

const skillStep = ({ command, file }: Style) =>
  `If you don't have the polar-config skill, run ${command('polar agent setup --skills project')} and read ${file('.agents/skills/polar-config/SKILL.md')}. It sets up Polar for this agent and adds the Polar skills to this project, so tell the user before you run it.`

const agentFillStep = (
  result: Omit<InitWritten, 'next'>,
  { command, file }: Style,
) =>
  imported(result) > 0
    ? [
        `${file(result.file)} matches the catalog on Polar, so the config is set up. If the user asked for no change, run ${command(configCommand('validate', result))} to confirm nothing would change, tell them it is ready and stop.`,
        `Otherwise make their change in ${file(result.file)}. Ask the user for any price you cannot find, never invent one.`,
      ]
    : [
        `Write the meters, benefits and products into ${file(result.file)} from this app's pricing. Ask the user for any price you cannot find, never invent one.`,
      ]

const agentSteps = (result: Outcome, style: Style) =>
  result.status === 'kept'
    ? [
        skillStep(style),
        `${style.file(result.file)} is saved as the draft catalog. Tell the user what it contains and ask before running ${style.command(`${configCommand('publish', result)} --confirm`)}.`,
      ]
    : [
        skillStep(style),
        ...agentFillStep(result, style),
        `Run ${style.command(`${configCommand('validate', result)} --json`)} and fix every error it reports in the file.`,
        'Tell the user what would change and wait for their go-ahead.',
        `Run ${style.command(`${configCommand('draft', result)} --confirm`)}. If it saves a draft, ask before running ${style.command(`${configCommand('publish', result)} --confirm`)}.`,
      ]

const manualSteps = (result: Outcome) => {
  if (result.status === 'kept') return [configCommand('publish', result)]
  return [
    imported(result) > 0
      ? `Review the meters, benefits and products in ${result.file}`
      : `Describe your meters, benefits and products in ${result.file}`,
    configCommand('validate', result),
    configCommand('draft', result),
  ]
}

const pendingInstall = ({ install }: Pick<InitWritten, 'install'>) =>
  install && install.status !== 'installed' ? [install.command] : []

export const nextSteps = (result: Outcome) => [
  ...pendingInstall(result),
  ...(result.caller === undefined
    ? manualSteps(result)
    : agentSteps(result, PLAIN)),
]

const importedSummary = ({ imported }: Pick<InitWritten, 'imported'>) =>
  [
    plural(imported.meters, 'meter'),
    plural(imported.benefits, 'benefit'),
    plural(imported.products, 'product'),
  ].join(', ')

const liveLines = (result: Finished) => {
  if (result.live === undefined) return []
  if (result.live === null) return [['Live', 'nothing published yet'] as const]
  const version = ui.printable(result.live.name ?? result.live.id)
  return [
    [
      'Live',
      result.already_enabled
        ? version
        : `${version}, your catalog as it was before`,
    ] as const,
  ]
}

const keyedLines = (keyed: InitWritten['keyed']) =>
  keyed.length === 0
    ? []
    : section(
        'External IDs',
        keyed
          .map(
            ({ resource, name, external_id }) =>
              `${ui.INDENT}${ui.green('+')} ${ui.printable(external_id)} ${ui.dim(`${resource} ${ui.printable(name)}`)}`,
          )
          .join('\n'),
      )

const skippedLines = (skipped: InitWritten['skipped']) =>
  skipped.length === 0
    ? []
    : [
        ui.blank,
        ui.warning(
          `Not in the config: ${plural(skipped.length, 'resource')} it cannot manage yet`,
        ),
        ...skipped.map(
          ({ resource, name, id, reason }) =>
            `${ui.INDENT}${ui.INDENT}${ui.printable(name)} ${ui.dim(`(${resource} ${id}) ${SKIP_REASONS[reason] ?? reason}`)}`,
        ),
      ]

const installLines = (install: InitWritten['install']) => {
  if (install === undefined) return []
  const status = install.status === 'installed' ? 'installed' : 'not installed'
  return [
    ['Package', `${packageOf(install.command.split(' '))} ${status}`] as const,
  ]
}

const alreadyEnabledLines = (result: Finished) =>
  result.already_enabled && result.status === 'written'
    ? [
        ui.blank,
        ui.warning(
          `${result.organization.name} already manages its catalog as code`,
        ),
        `${ui.INDENT}${ui.INDENT}${ui.dim(`${result.file} is a snapshot of it. If another config file applies to ${result.organization.name}, keep only one.`)}`,
      ]
    : []

const installStep = (result: Pick<InitWritten, 'install'>) =>
  pendingInstall(result).map(
    (command) => `Install the config package: ${ui.command(command)}`,
  )

const agentName = (agents: InitWritten['agents']) =>
  agents?.names.length === 1 ? agents.names[0]! : 'your agent'

const CONFIG_DOCS = 'https://polar.sh/docs/integrate/cli/config'

type Rows = ReadonlyArray<readonly [string, string]>

const options = (entries: ReadonlyArray<readonly [string, Rows]>) => {
  return entries.flatMap(([title, rows], number) => {
    const width = Math.max(...rows.map(([label]) => label.length))
    return [
      ui.blank,
      heading(`${ui.dim(`Option ${number + 1}`)}  ${title}`),
      ...ui
        .keyValue(
          rows.map(([label, value], index) => [
            `${index + 1}  ${label.padEnd(width)}`,
            value,
          ]),
        )
        .split('\n')
        .map((row) => `${ui.INDENT}${row}`),
    ]
  })
}

const guideLines = (result: InitWritten) => {
  const existing = imported(result) > 0
  const file = ui.bold(result.file)
  const validate = ui.command(configCommand('validate', result))
  const draft = ui.command(configCommand('draft', result))
  const docs = ['Read the docs', ui.cyan(CONFIG_DOCS)] as const
  return section(
    'Next',
    [
      `${ui.INDENT}${
        existing
          ? 'Your config matches what is on Polar. Pick one way to continue.'
          : 'Your config is empty. Pick one way to fill it in.'
      }`,
      ...installStep(result).map((line) => `${ui.INDENT}${line}`),
      ...options([
        [
          `Hand it to ${agentName(result.agents)}`,
          [
            ...(result.agents?.ready === false
              ? [['Set up the agent', ui.command('polar agent setup')] as const]
              : []),
            ['Ask it', '"Help me set up billing with my Polar config"'],
          ],
        ],
        [
          'Do it yourself',
          existing
            ? [
                docs,
                ['Edit the config', file],
                ['Preview the change', validate],
                ['Save it to the draft', draft],
              ]
            : [
                docs,
                ['Add your meters, benefits and products', file],
                ['Preview what would be created', validate],
                ['Save it to the draft', draft],
              ],
        ],
      ]),
    ].join('\n'),
  )
}

const keptLines = (result: InitKept) =>
  section(
    'Next',
    ui.keyValue([
      ...installStep(result).map((line) => ['Install', line] as const),
      ['Make it live', ui.command(configCommand('publish', result))],
    ]),
  )

const nextLines = (result: Finished) => {
  if (result.caller !== undefined) return agentLines(result)
  return result.status === 'kept' ? keptLines(result) : guideLines(result)
}

const agentLines = (result: Finished) =>
  section(
    'Next',
    [...installStep(result), ...agentSteps(result, HIGHLIGHTED)]
      .map((step, index) => `${ui.INDENT}${index + 1}  ${step}`)
      .join('\n'),
  )

const headline = (result: Finished) =>
  result.status === 'kept'
    ? [
        ui.success(`Config is on for ${result.organization.name}`),
        `${ui.INDENT}${ui.INDENT}${ui.dim(`${result.file} is saved as the draft catalog. Nothing changes for customers until you publish it.`)}`,
      ]
    : [
        ui.success('Your billing config is ready'),
        `${ui.INDENT}${ui.INDENT}${ui.dim('Nice work, your billing now lives in code')}`,
      ]

const renderWritten = (result: Finished) => [
  ...headline(result),
  ...alreadyEnabledLines(result),
  ...section(
    'Summary',
    ui.keyValue([
      ['Organization', result.organization.name],
      ['Environment', result.organization.environment],
      ['File', result.file],
      result.status === 'kept'
        ? [
            'Draft',
            `${plural(result.drafted.length, 'entry', 'entries')} (${tally(result.drafted)})`,
          ]
        : ['Imported', importedSummary(result)],
      ...liveLines(result),
      ...installLines(result.install),
    ]),
  ),
  ...(result.status === 'written' ? keyedLines(result.keyed) : []),
  ...skippedLines(result.skipped),
  ...nextLines(result),
  ui.blank,
]

export const RERUN = [
  'polar config init --confirm',
  'polar config init --confirm --external-id <id>=<external ID>',
]

const renderRequired = (result: InitRequired) => [
  ui.blank,
  ui.warning(
    `${plural(result.external_ids.length, 'resource')} in ${result.organization.name} need an external ID`,
  ),
  ...result.external_ids.map(
    ({ resource, id, name, external_id }) =>
      `${ui.INDENT}${ui.INDENT}${ui.printable(external_id)} ${ui.dim(`${resource} ${ui.printable(name)} (${id})`)}`,
  ),
  ...section(
    'Next',
    [
      `${ui.INDENT}Use these suggestions with ${ui.command(result.next[0]!)}`,
      `${ui.INDENT}Override some of them with ${ui.command(result.next[1]!)}`,
    ].join('\n'),
  ),
  ui.blank,
]

export const renderInit = (result: InitOutput) =>
  result.status === 'external_ids_required'
    ? renderRequired(result)
    : renderWritten(result)
