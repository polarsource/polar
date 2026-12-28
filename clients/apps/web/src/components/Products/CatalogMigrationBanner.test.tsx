import { renderWithProviders } from '@/test-utils/render'
import { schemas } from '@polar-sh/client'
import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { CatalogMigrationStatus } from './CatalogMigrationBanner'

const renderDone = (
  migration: Partial<schemas['CatalogMigration']>,
  leftover = 0,
) =>
  renderWithProviders(
    <CatalogMigrationStatus
      view={{
        kind: 'done',
        migration: {
          subscriptions_count: 0,
          customers_count: 0,
          ...migration,
        } as schemas['CatalogMigration'],
        leftover,
        leftoverCustomers: 0,
        notMigrating: 5,
      }}
      onMigrate={() => {}}
      onDismiss={() => {}}
    />,
  )

describe('CatalogMigrationStatus', () => {
  it.each([
    ['subscriptions were scheduled', { subscriptions_count: 8 }, 0],
    ['only meter balances moved', { customers_count: 2 }, 0],
    ['some subscriptions were left over', { subscriptions_count: 8 }, 1],
    ['nothing moved', {}, 0],
  ])(
    'names the subscriptions that stay behind when %s',
    (_, migration, leftover) => {
      renderDone(migration, leftover)
      expect(
        screen.getByText(/5 subscriptions can't migrate right now\./),
      ).toBeInTheDocument()
    },
  )
})
