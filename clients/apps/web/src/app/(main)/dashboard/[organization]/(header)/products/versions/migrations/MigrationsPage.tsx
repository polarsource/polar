'use client'

import { useCatalogMigrations } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { VersionsPageFrame } from '../VersionsPageFrame'
import { MigrationsTable } from './MigrationsTable'

export const MigrationsPage = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const { data, isError, refetch } = useCatalogMigrations(organization.id)

  return (
    <VersionsPageFrame
      organization={organization}
      title={
        <Text variant="heading-xxs" as="h1">
          Migrations
        </Text>
      }
    >
      {isError ? (
        <Alert
          variant="danger"
          title="Could not load migrations"
          actions={[{ text: 'Retry', onClick: () => refetch() }]}
        />
      ) : data && !data.items.length ? (
        <Text color="muted">No customers have been migrated yet</Text>
      ) : data ? (
        <MigrationsTable organization={organization} migrations={data.items} />
      ) : null}
    </VersionsPageFrame>
  )
}
