import type {
  AppliedEntry,
  LoadedConfig,
  ServerError,
} from '@/schemas/BillingConfig'
import { entryKey, record } from '@/utils/billing-config/describe'

export const NEW_VERSION_ID = 'new_version_id'

const CONSEQUENCES: Record<string, (currentIdNote: string) => string> = {
  products: (currentIdNote) =>
    `Code that uses its current ID${currentIdNote} will stop working, for example a checkout fails with "Product is no longer sold".`,
  benefits: (currentIdNote) =>
    `Customers who already have it keep the current ID${currentIdNote} and new customers get the new one, so code that checks for the current ID misses them.`,
  meters: (currentIdNote) =>
    `Code that reads usage with its current ID${currentIdNote} will read the old meter.`,
}

export const newIdLead = (path: string) => `Publishing gives ${path} a new ID. `

export const versionedEntries = (planned: ReadonlyArray<AppliedEntry>) =>
  planned.filter(
    ({ section, action }) =>
      action === 'updated' && Object.hasOwn(CONSEQUENCES, section),
  )

export const versionKey = ({
  section,
  id,
}: Pick<AppliedEntry, 'section' | 'id'>) => `${section}.${id}`

const indexOf = (config: LoadedConfig, { section, id }: AppliedEntry) => {
  const entries = record(config.input)?.[section]
  return Array.isArray(entries)
    ? entries.findIndex((entry) => entryKey(entry) === id)
    : -1
}

export const newVersionIssues = (
  config: LoadedConfig,
  planned: ReadonlyArray<AppliedEntry>,
  currentIds: ReadonlyMap<string, string>,
): ReadonlyArray<typeof ServerError.Type> =>
  versionedEntries(planned).flatMap((entry) => {
    const index = indexOf(config, entry)
    const consequence = CONSEQUENCES[entry.section]
    if (index === -1 || consequence === undefined) return []
    const currentId = currentIds.get(versionKey(entry))
    return [
      {
        severity: 'warning',
        type: NEW_VERSION_ID,
        loc: ['body', entry.section, index],
        msg: [
          newIdLead(versionKey(entry)),
          consequence(currentId === undefined ? '' : ` (${currentId})`),
          ` Refer to it by its external ID "${entry.id}" instead.`,
        ].join(''),
      },
    ]
  })
