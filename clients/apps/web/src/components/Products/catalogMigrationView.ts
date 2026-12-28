import { schemas } from '@polar-sh/client'

// Past this without a batch, the worker most likely gave up on the migration.
export const STALLED_AFTER_MS = 10 * 60 * 1000

export type CatalogMigrationView =
  | { kind: 'none' }
  | { kind: 'idle'; preview: schemas['CatalogOutdatedSummary'] }
  | {
      kind: 'running' | 'stalled'
      migration: schemas['CatalogMigration']
    }
  | {
      kind: 'done'
      migration: schemas['CatalogMigration']
      leftover: number
      leftoverCustomers: number
      notMigrating: number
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
  preview: schemas['CatalogOutdatedSummary'] | undefined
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
      leftover: preview?.subscriptions_count ?? 0,
      leftoverCustomers: preview?.customers_count ?? 0,
      notMigrating: preview
        ? preview.canceling_subscriptions_count +
          preview.changing_subscriptions_count +
          preview.past_due_subscriptions_count +
          preview.paused_subscriptions_count
        : 0,
    }
  }
  if (
    preview &&
    (preview.subscriptions_count > 0 || preview.customers_count > 0)
  ) {
    return { kind: 'idle', preview }
  }
  return { kind: 'none' }
}
