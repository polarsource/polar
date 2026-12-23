'use client'

import { CatalogMigrationBanner } from '@/components/Products/CatalogMigrationBanner'
import { useCatalogMigrations } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { VersionsPageFrame } from '../VersionsPageFrame'
import { MigrationsTable } from './MigrationsTable'

export const MigrationsPage = ({
  organization,
  linkedMigrationId,
}: {
  organization: schemas['Organization']
  linkedMigrationId?: string
}) => {
  const {
    data,
    isLoadingError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    fetchNextPage,
  } = useCatalogMigrations(organization.id)
  const migrations = data?.pages.flatMap((page) => page.items)

  return (
    <VersionsPageFrame
      organization={organization}
      title={
        <Text variant="heading-xxs" as="h1">
          Migrations
        </Text>
      }
    >
      <Box flexDirection="column" rowGap="2xl">
        <CatalogMigrationBanner organization={organization} />
        {isLoadingError ? (
          <Alert
            variant="danger"
            title="Could not load migrations"
            actions={[{ text: 'Retry', onClick: () => refetch() }]}
          />
        ) : migrations && !migrations.length ? (
          <Text color="muted">No customers have been migrated yet</Text>
        ) : migrations ? (
          <Box flexDirection="column">
            <MigrationsTable
              organization={organization}
              migrations={migrations}
              linkedMigrationId={linkedMigrationId}
            />
            {isFetchNextPageError ? (
              <Alert
                variant="danger"
                title="Could not load more migrations"
                actions={[{ text: 'Retry', onClick: () => fetchNextPage() }]}
              />
            ) : hasNextPage ? (
              <Box justifyContent="center" paddingVertical="l">
                <Button
                  variant="ghost"
                  size="sm"
                  loading={isFetchingNextPage}
                  onClick={() => fetchNextPage()}
                >
                  Show more
                </Button>
              </Box>
            ) : null}
          </Box>
        ) : null}
      </Box>
    </VersionsPageFrame>
  )
}
