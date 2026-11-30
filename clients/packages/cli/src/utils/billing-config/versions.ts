import { isDeepStrictEqual } from 'node:util'
import type {
  AppliedEntry,
  ConfigIssue,
  LoadedConfig,
  ServerError,
} from '@/schemas/BillingConfig'
import { entryKey, record } from '@/utils/billing-config/describe'

const NEW_VERSION_ID = 'new_version_id'

type FieldChange = AppliedEntry['diff'][number]

type SourcePath = ReadonlyArray<string | number>

const CONSEQUENCES: Record<string, string> = {
  products:
    'Code that stores its current ID stops working: a checkout with it fails with "Product is no longer sold".',
  benefits:
    'Customers who already have it keep the current ID and new customers get the new one, so code that checks for the current ID misses them.',
  meters: 'Code that reads usage with its current ID reads the old meter.',
}

const NOUNS: Record<string, string> = {
  prices: 'price',
  custom_fields: 'custom fields',
  recurring_interval: 'billing interval',
  recurring_interval_count: 'billing interval',
  meter_interval: 'meter cycle',
  meter_interval_count: 'meter cycle',
}

interface NewVersionCause {
  readonly description: string
  readonly path: SourcePath
  readonly got?: unknown
  readonly target: 'key' | 'value'
}

export interface NewVersion {
  readonly error: typeof ServerError.Type
  readonly cause: NewVersionCause
}

const newIdLead = (path: string) => `Publishing gives ${path} a new ID. `

export const NEW_ID_NOTE =
  'Changed products, benefits and meters get new IDs; use external IDs.'

// Human output keeps these to one note; --json carries every issue
export const shownIssues = (issues: ReadonlyArray<ConfigIssue>) =>
  issues.filter(({ code }) => code !== NEW_VERSION_ID)

export const getsNewIds = (issues: ReadonlyArray<ConfigIssue>) =>
  issues.some(({ code }) => code === NEW_VERSION_ID)

export const versionedEntries = (planned: ReadonlyArray<AppliedEntry>) =>
  planned.filter(
    ({ section, action }) =>
      action === 'updated' && Object.hasOwn(CONSEQUENCES, section),
  )

export const versionKey = ({
  section,
  id,
}: Pick<AppliedEntry, 'section' | 'id'>) => `${section}.${id}`

const valueAt = (input: unknown, path: SourcePath): unknown =>
  path.reduce<unknown>(
    (current, segment) =>
      typeof current === 'object' && current !== null
        ? (current as Record<string | number, unknown>)[segment]
        : undefined,
    input,
  )

const isContainer = (value: unknown) =>
  typeof value === 'object' && value !== null

const firstDifference = (
  before: unknown,
  after: unknown,
  path: SourcePath,
): SourcePath => {
  const keys = Array.isArray(after)
    ? after.map((_, index) => index)
    : Object.keys(record(after) ?? {})
  if (!isContainer(before) || !isContainer(after)) return path
  const key = keys.find(
    (segment) =>
      !isDeepStrictEqual(valueAt(before, [segment]), valueAt(after, [segment])),
  )
  return key === undefined
    ? path
    : firstDifference(valueAt(before, [key]), valueAt(after, [key]), [
        ...path,
        key,
      ])
}

// The planned value can hold fields the file leaves out: point at the closest one it has
const inFile = (input: unknown, path: SourcePath, entry: SourcePath) => {
  let found = path
  while (found.length > entry.length && valueAt(input, found) === undefined) {
    found = found.slice(0, -1)
  }
  while (
    found.length > entry.length &&
    typeof found.at(-1) === 'number' &&
    isContainer(valueAt(input, found))
  ) {
    found = found.slice(0, -1)
  }
  return found
}

const noun = ({ field }: FieldChange, path: SourcePath) => {
  const leaf = path.findLast((segment) => typeof segment === 'string')
  if (field === 'properties' && leaf !== undefined) {
    return leaf.replaceAll('_', ' ')
  }
  return NOUNS[field] ?? field.replaceAll('_', ' ')
}

const others = (count: number) => {
  if (count === 0) return ''
  return ` and ${count} more ${count === 1 ? 'field' : 'fields'}`
}

const fallback = (entry: SourcePath): NewVersionCause => ({
  description: 'a field changed',
  path: [...entry, 'external_id'],
  target: 'value',
})

const directCause = (
  input: unknown,
  entry: SourcePath,
  changes: ReadonlyArray<FieldChange>,
): NewVersionCause | undefined => {
  const [first] = changes
  if (first === undefined) return undefined
  const changed = firstDifference(first.before, first.after, [first.field])
  const path = inFile(input, [...entry, ...changed], entry)
  if (path.length === entry.length) return undefined
  const value = valueAt(input, path)
  return {
    description: `${noun(first, changed)}${others(changes.length - 1)} changed`,
    path,
    got: isContainer(value) ? undefined : value,
    target: isContainer(value) ? 'key' : 'value',
  }
}

interface Reference {
  readonly path: SourcePath
  readonly kind: string
  readonly id: unknown
}

const items = (value: unknown) => (Array.isArray(value) ? value : [])

const references = (
  section: string,
  document: unknown,
): ReadonlyArray<Reference> => {
  const fields = record(document) ?? {}
  if (section === 'benefits') {
    const meter = record(fields['properties'])?.['meter']
    return meter === undefined
      ? []
      : [{ path: ['properties', 'meter'], kind: 'meter', id: meter }]
  }
  return [
    ...items(fields['prices']).flatMap((price, index) =>
      record(price)?.['meter'] === undefined
        ? []
        : [
            {
              path: ['prices', index, 'meter'],
              kind: 'meter',
              id: record(price)?.['meter'],
            },
          ],
    ),
    ...items(fields['benefits']).map((id, index) => ({
      path: ['benefits', index],
      kind: 'benefit',
      id,
    })),
    ...items(fields['custom_fields']).map((attached, index) => ({
      path: ['custom_fields', index, 'field'],
      kind: 'custom field',
      id: record(attached)?.['field'],
    })),
  ]
}

const REFERENCED_SECTIONS: Record<string, string> = {
  meter: 'meters',
  benefit: 'benefits',
  'custom field': 'custom_fields',
}

const referenceCause = (
  input: unknown,
  entry: SourcePath,
  updated: ReadonlySet<string>,
): NewVersionCause | undefined => {
  const [section = ''] = entry
  const reference = references(String(section), valueAt(input, entry)).find(
    ({ kind, id }) => updated.has(`${REFERENCED_SECTIONS[kind]}.${String(id)}`),
  )
  return (
    reference && {
      description: `uses ${reference.kind} ${String(reference.id)}, which changed`,
      path: [...entry, ...reference.path],
      got: reference.id,
      target: 'value',
    }
  )
}

const cause = (
  config: LoadedConfig,
  entry: SourcePath,
  { diff }: AppliedEntry,
  updated: ReadonlySet<string>,
) =>
  directCause(
    config.input,
    entry,
    diff.filter(({ before, after }) => !isDeepStrictEqual(before, after)),
  ) ??
  referenceCause(config.input, entry, updated) ??
  fallback(entry)

const indexOf = (config: LoadedConfig, { section, id }: AppliedEntry) => {
  const entries = record(config.input)?.[section]
  return Array.isArray(entries)
    ? entries.findIndex((entry) => entryKey(entry) === id)
    : -1
}

export const newVersions = (
  config: LoadedConfig,
  planned: ReadonlyArray<AppliedEntry>,
  currentIds: ReadonlyMap<string, string>,
): ReadonlyArray<NewVersion> => {
  const updated = new Set(
    planned
      .filter(({ action }) => action === 'updated')
      .map((entry) => versionKey(entry)),
  )
  return versionedEntries(planned).flatMap((entry) => {
    const index = indexOf(config, entry)
    const consequence = CONSEQUENCES[entry.section]
    if (index === -1 || consequence === undefined) return []
    const currentId = currentIds.get(versionKey(entry))
    return [
      {
        error: {
          severity: 'warning',
          type: NEW_VERSION_ID,
          loc: ['body', entry.section, index],
          msg: [
            newIdLead(versionKey(entry)),
            consequence,
            ` With API version 2027-01, use the external ID "${entry.id}" instead`,
            currentId === undefined ? '.' : ` of ${currentId}.`,
          ].join(''),
        },
        cause: cause(config, [entry.section, index], entry, updated),
      },
    ]
  })
}
