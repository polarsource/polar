import { schemas } from '@polar-sh/client'

export interface CatalogKeyRow {
  resource: schemas['CatalogResource']
  id: string
  name: string
  detail?: string
  externalId: string | null
}

export const rowKey = ({
  resource,
  id,
}: Pick<CatalogKeyRow, 'resource' | 'id'>) => `${resource}:${id}`

export const isExternalId = (key: string) =>
  /^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(key)

const slugify = (name: string) =>
  name
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '')

// The same suggestions as `polar config init` in the CLI.
export const suggestKeys = (rows: CatalogKeyRow[]): Record<string, string> => {
  const taken = new Set(
    rows.flatMap((row) =>
      row.externalId === null ? [] : [`${row.resource}:${row.externalId}`],
    ),
  )
  const suggestions: Record<string, string> = {}
  for (const row of rows) {
    if (row.externalId !== null) continue
    const base = slugify(row.name) || row.resource
    let key = base
    for (let n = 2; taken.has(`${row.resource}:${key}`); n++) {
      key = `${base}_${n}`
    }
    taken.add(`${row.resource}:${key}`)
    suggestions[rowKey(row)] = key
  }
  return suggestions
}

export const keyErrors = (
  rows: CatalogKeyRow[],
  keys: Record<string, string>,
): Record<string, string> => {
  const counts = new Map<string, number>()
  for (const row of rows) {
    const scoped = `${row.resource}:${row.externalId ?? keys[rowKey(row)]}`
    counts.set(scoped, (counts.get(scoped) ?? 0) + 1)
  }
  const errors: Record<string, string> = {}
  for (const row of rows) {
    if (row.externalId !== null) continue
    const key = keys[rowKey(row)]
    if (!isExternalId(key)) {
      errors[rowKey(row)] =
        'Use letters, digits, "_", "-", "." and ":", starting with a letter or digit.'
    } else if ((counts.get(`${row.resource}:${key}`) ?? 0) > 1) {
      errors[rowKey(row)] = `Another ${row.resource} has this key.`
    }
  }
  return errors
}
