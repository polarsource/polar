import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { STALLED_AFTER_MS, catalogMigrationView } from './catalogMigrationView'

const now = Date.parse('2026-12-03T12:00:00Z')

const migration = (
  overrides: Partial<schemas['CatalogMigration']> = {},
): schemas['CatalogMigration'] => ({
  id: 'migration',
  organization_id: 'org',
  catalog_id: 'catalog',
  customer_ids: null,
  status: 'running',
  subscriptions_count: 200,
  switched_subscriptions_count: 0,
  pending_subscriptions_count: 0,
  customers_count: 0,
  completed_at: null,
  created_at: new Date(now - 5_000).toISOString(),
  modified_at: new Date(now - 1_000).toISOString(),
  ...overrides,
})

const preview = (subscriptions_count: number, customers_count = 0) => ({
  subscriptions_count,
  scheduled_subscriptions_count: 0,
  canceling_subscriptions_count: 0,
  changing_subscriptions_count: 0,
  past_due_subscriptions_count: 3,
  paused_subscriptions_count: 2,
  customers_count,
  items: [],
})

describe('catalogMigrationView', () => {
  it('offers to migrate when subscriptions are on older versions', () => {
    expect(
      catalogMigrationView({
        latest: null,
        preview: preview(8),
        watched: null,
        now,
      }).kind,
    ).toBe('idle')
  })

  it('shows progress while running, even without a watched run', () => {
    expect(
      catalogMigrationView({
        latest: migration(),
        preview: undefined,
        watched: null,
        now,
      }).kind,
    ).toBe('running')
  })

  it('reports a stall once no batch landed for too long', () => {
    const stale = new Date(now - STALLED_AFTER_MS - 1).toISOString()
    expect(
      catalogMigrationView({
        latest: migration({ modified_at: stale }),
        preview: undefined,
        watched: null,
        now,
      }).kind,
    ).toBe('stalled')
    expect(
      catalogMigrationView({
        latest: migration({ modified_at: null, created_at: stale }),
        preview: undefined,
        watched: null,
        now,
      }).kind,
    ).toBe('stalled')
  })

  it('reports the end of a watched run with what is left over', () => {
    const completed = migration({ status: 'completed' })
    expect(
      catalogMigrationView({
        latest: completed,
        preview: preview(6, 2),
        watched: completed,
        now,
      }),
    ).toEqual({
      kind: 'done',
      migration: completed,
      leftover: 6,
      leftoverCustomers: 2,
      notMigrating: 5,
    })
  })

  it('does not report an old migration on a later visit', () => {
    expect(
      catalogMigrationView({
        latest: migration({ status: 'completed' }),
        preview: preview(0),
        watched: null,
        now,
      }).kind,
    ).toBe('none')
  })

  it('offers to move credits alone', () => {
    expect(
      catalogMigrationView({
        latest: migration({ status: 'completed' }),
        preview: preview(0, 4),
        watched: null,
        now,
      }).kind,
    ).toBe('idle')
  })
})
