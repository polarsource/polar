import type { AppliedEntry } from '@/schemas/BillingConfig'
import {
  Rendered,
  describeValue,
  name,
  priceGroups,
} from '@/utils/billing-config/describe'
import { meterCycle, recurrence } from '@/utils/billing-config/sentences'
import * as ui from '@/utils/ui'

type Action = AppliedEntry['action']
type Change = AppliedEntry['diff'][number]
type Color = (text: string) => string

export const MARKS: Record<Action, string> = {
  created: ui.green('+'),
  updated: ui.yellow('~'),
  unchanged: ui.dim('='),
  removed: ui.red('-'),
}

const INLINE_LIMIT = 40

const describe = (input: unknown) => {
  if (input === undefined || input === null) return undefined
  const readable = describeValue(input)
  if (readable !== undefined) return readable
  if (typeof input !== 'object') return JSON.stringify(input)
  const inline = JSON.stringify(input)
  return inline.length <= INLINE_LIMIT ? inline : JSON.stringify(input, null, 2)
}

export const valueLines = (input: unknown) =>
  (describe(input) ?? 'unset').split('\n')

const isInline = (input: unknown) => valueLines(input).length === 1

const paint = (input: unknown, color: Color) =>
  input === undefined || input === null
    ? ui.dim('unset')
    : color(valueLines(input)[0] ?? '')

const row = (
  indent: string,
  label: string,
  width: number,
  first: string,
  rest: string[] = [],
) => [
  `${indent}${ui.dim(label.padEnd(width))}  ${first}`,
  ...rest.map((line) => `${indent}${' '.repeat(width + 2)}${line}`),
]

export type Mark = ' ' | '-' | '+'

const sharedPrefix = (
  before: ReadonlyArray<string>,
  after: ReadonlyArray<string>,
) => {
  const index = before.findIndex((line, i) => line !== after[i])
  return Math.min(index === -1 ? before.length : index, after.length)
}

const marked = (mark: Mark, lines: ReadonlyArray<string>) =>
  lines.map((line) => ({ mark, line }))

export const lineDiff = (
  before: ReadonlyArray<string>,
  after: ReadonlyArray<string>,
) => {
  const start = sharedPrefix(before, after)
  const end = sharedPrefix(
    before.slice(start).toReversed(),
    after.slice(start).toReversed(),
  )
  return [
    ...marked(' ', before.slice(0, start)),
    ...marked('-', before.slice(start, before.length - end)),
    ...marked('+', after.slice(start, after.length - end)),
    ...marked(' ', before.slice(before.length - end)),
  ]
}

const MARK_COLORS: Record<Mark, Color> = {
  ' ': (text) => text,
  '-': ui.red,
  '+': ui.green,
}

const formatChange = (
  indent: string,
  change: Change,
  action: Action,
  width: number,
) => {
  if (action === 'created') {
    const [first = '', ...rest] = valueLines(change.after).map(ui.green)
    return row(indent, change.field, width, first, rest)
  }
  const inline = `${paint(change.before, ui.red)} ${ui.dim('→')} ${paint(change.after, ui.green)}`
  const fits =
    indent.length + width + 2 + Bun.stringWidth(inline) <= ui.boxInner()
  if (isInline(change.before) && isInline(change.after) && fits) {
    return row(indent, change.field, width, inline)
  }
  return [
    `${indent}${ui.dim(change.field)}`,
    ...lineDiff(valueLines(change.before), valueLines(change.after)).map(
      ({ mark, line }) =>
        `${indent}${ui.INDENT}${MARK_COLORS[mark](`${mark} ${line}`)}`,
    ),
  ]
}

const expand = (change: Change): Change[] => {
  const before = priceGroups(change.before, change.after)
  const after = priceGroups(change.after, change.before)
  if (before === undefined && after === undefined) return [change]
  const labels = [
    ...new Set([...(before ?? []), ...(after ?? [])].map(({ label }) => label)),
  ]
  return labels.flatMap((label) => {
    const was = before?.find((group) => group.label === label)?.text
    const is = after?.find((group) => group.label === label)?.text
    return was?.text === is?.text
      ? []
      : [{ field: `${change.field} (${label})`, before: was, after: is }]
  })
}

const mergeRecurrence = (diff: ReadonlyArray<Change>): Change[] => {
  const interval = diff.find((change) => change.field === 'recurring_interval')
  const count = diff.find(
    (change) => change.field === 'recurring_interval_count',
  )
  if (interval === undefined || count === undefined) return [...diff]
  const merged: Change = {
    field: 'recurrence',
    before: new Rendered(recurrence(interval.before, count.before)),
    after: new Rendered(recurrence(interval.after, count.after)),
  }
  return diff.flatMap((change) => {
    if (change === interval) return [merged]
    return change === count ? [] : [change]
  })
}

const merge = (
  diff: ReadonlyArray<Change>,
  fields: ReadonlyArray<string>,
  field: string,
  render: (values: Record<string, unknown>) => string | undefined,
): Change[] => {
  const parts = diff.filter((change) => fields.includes(change.field))
  if (parts.length === 0) return [...diff]
  const side = (key: 'before' | 'after') => {
    const text = render(
      Object.fromEntries(parts.map((change) => [change.field, change[key]])),
    )
    return text === undefined ? null : new Rendered(text)
  }
  const merged: Change = { field, before: side('before'), after: side('after') }
  return diff.flatMap((change) => {
    if (change === parts[0]) return [merged]
    return parts.includes(change) ? [] : [change]
  })
}

const SETTING_VALUES: Record<string, (value: string) => string> = {
  currency: (value) => value.toUpperCase(),
  tax: (value) => value,
}

const settingValue = (field: string, value: unknown) =>
  typeof value === 'string' && SETTING_VALUES[field]
    ? new Rendered(SETTING_VALUES[field](value))
    : value

const renderSetting = (change: Change): Change => ({
  ...change,
  before: settingValue(change.field, change.before),
  after: settingValue(change.field, change.after),
})

const METER_CYCLE = ['meter_interval', 'meter_interval_count']

const mergeMeterCycle = (diff: ReadonlyArray<Change>) =>
  METER_CYCLE.every((field) => diff.some((change) => change.field === field))
    ? merge(diff, METER_CYCLE, 'meter cycle', (values) =>
        meterCycle(values['meter_interval'], values['meter_interval_count']),
      )
    : [...diff]

export const fieldChanges = (diff: ReadonlyArray<Change>, section?: string) =>
  mergeMeterCycle(mergeRecurrence(diff))
    .map((change) => (section === 'settings' ? renderSetting(change) : change))
    .flatMap(expand)
    .map((change) => ({ ...change, field: name(change.field) }))

export const formatRows = (
  indent: string,
  diff: ReadonlyArray<Change>,
  action: Action,
  section?: string,
) => {
  const changes = fieldChanges(diff, section)
  const width = Math.max(0, ...changes.map((change) => change.field.length))
  return changes.flatMap((change) =>
    formatChange(indent, change, action, width),
  )
}

type Labels = Record<Action, string>

const DONE = {
  created: 'created',
  updated: 'updated',
  unchanged: 'unchanged',
  removed: 'removed',
  deprecated: 'deprecated',
}

const PLANNED = {
  created: 'to add',
  updated: 'to change',
  unchanged: 'unchanged',
  removed: 'to remove',
  deprecated: 'to deprecate',
}

const COLORS: Record<Action, Color> = {
  created: ui.green,
  updated: ui.yellow,
  unchanged: ui.dim,
  removed: ui.red,
}

const count = (entries: ReadonlyArray<AppliedEntry>, action: Action) =>
  entries.filter((entry) => entry.action === action).length

type Part = readonly [total: number, label: string, color: Color]

const parts = (
  entries: ReadonlyArray<AppliedEntry>,
  labels: Labels & { readonly deprecated: string },
  first: ReadonlyArray<'created' | 'updated'>,
): ReadonlyArray<Part> => {
  const deprecated = entries.filter(
    (entry) => entry.action === 'removed' && entry.reason === 'deprecated',
  ).length
  const removed = count(entries, 'removed') - deprecated
  return [
    ...first.map((action): Part => [
      count(entries, action),
      labels[action],
      COLORS[action],
    ]),
    ...(deprecated > 0
      ? [[deprecated, labels.deprecated, COLORS.removed] as const]
      : []),
    ...(removed > 0
      ? [[removed, labels.removed, COLORS.removed] as const]
      : []),
    [count(entries, 'unchanged'), labels.unchanged, COLORS.unchanged],
  ]
}

const painted = (items: ReadonlyArray<Part>) =>
  items
    .map(([total, label, color]) =>
      (total === 0 ? ui.dim : color)(`${total} ${label}`),
    )
    .join(', ')

export const tally = (entries: ReadonlyArray<AppliedEntry>) =>
  painted(parts(entries, DONE, ['created', 'updated']))

export const changeCount = (entries: ReadonlyArray<AppliedEntry>) =>
  count(entries, 'created') +
  count(entries, 'updated') +
  count(entries, 'removed')

export const planTally = (entries: ReadonlyArray<AppliedEntry>) =>
  painted(parts(entries, PLANNED, ['updated', 'created']))

export const planTallyText = (entries: ReadonlyArray<AppliedEntry>) =>
  parts(entries, PLANNED, ['updated', 'created'])
    .map(([total, label]) => `${total} ${label}`)
    .join(', ')

export const updatedIds = (
  entries: ReadonlyArray<AppliedEntry>,
  section: string,
) =>
  new Set(
    entries
      .filter(
        (entry) => entry.section === section && entry.action === 'updated',
      )
      .map(({ id }) => name(id)),
  )

export const planSummary = (entries: ReadonlyArray<AppliedEntry>) =>
  `${ui.INDENT}${ui.dim('Changes:')} ${planTally(entries)}`
