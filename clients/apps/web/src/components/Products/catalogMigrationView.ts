import { schemas } from '@polar-sh/client'

// Past this without a batch, the worker most likely gave up on the migration.
export const STALLED_AFTER_MS = 10 * 60 * 1000

export type CatalogMigrationView =
  | { kind: 'none' }
  | { kind: 'idle'; preview: schemas['CatalogOutdatedCounts'] }
  | {
      kind: 'running' | 'stalled'
      migration: schemas['CatalogMigration']
    }
  | {
      kind: 'done'
      migration: schemas['CatalogMigration']
      leftover: number
      leftoverCustomers: number
    }

// `watched` is the migration this page saw running: only that one gets a
// done state, so a later visit doesn't keep reporting an old migration.
export const catalogMigrationView = ({
  latest,
  preview,
  watched,
  now,
}: {
  latest: schemas['CatalogMigration'] | null | undefined
  preview: schemas['CatalogOutdatedCounts'] | undefined
  watched: schemas['CatalogMigration'] | null
  now: number
}): CatalogMigrationView => {
  if (latest?.status === 'running') {
    const lastProgress = Date.parse(latest.modified_at ?? latest.created_at)
    return {
      kind: now - lastProgress > STALLED_AFTER_MS ? 'stalled' : 'running',
      migration: latest,
    }
  }
  if (watched?.status === 'completed') {
    return {
      kind: 'done',
      migration: watched,
      leftover: preview?.switch_at_renewal ?? 0,
      leftoverCustomers: preview?.move_credits ?? 0,
    }
  }
  if (preview && (preview.switch_at_renewal > 0 || preview.move_credits > 0)) {
    return { kind: 'idle', preview }
  }
  return { kind: 'none' }
}
