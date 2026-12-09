'use client'

import { useCatalogMigrations } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { VersionsPageFrame } from '../VersionsPageFrame'
import { MigrationsTable } from './MigrationsTable'

export const MigrationsPage = ({
  organization,
}: {
  organization: schemas['Organization']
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
        <Heading level={1} size="xxs">
          Migrations
        </Heading>
      }
    >
      {isLoadingError ? (
        <Alert
          variant="danger"
          title="Could not load migrations"
          actions={[{ text: 'Retry', onClick: () => refetch() }]}
        />
      ) : migrations && !migrations.length ? (
        <Text color="text-secondary">No customers have been migrated yet</Text>
      ) : migrations ? (
        <>
          <MigrationsTable
            organization={organization}
            migrations={migrations}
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
        </>
      ) : null}
    </VersionsPageFrame>
  )
}
