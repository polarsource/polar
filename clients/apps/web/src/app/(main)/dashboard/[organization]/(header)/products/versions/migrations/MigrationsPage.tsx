'use client'

import { useCatalogMigrations } from '@/hooks/queries/catalogs'
import { useInViewport } from '@/hooks/utils'
import { schemas } from '@polar-sh/client'
import { Alert, Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect } from 'react'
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

  const { ref: endRef, inViewport } = useInViewport<HTMLDivElement>()
  useEffect(() => {
    if (
      inViewport &&
      hasNextPage &&
      !isFetchingNextPage &&
      !isFetchNextPageError
    )
      fetchNextPage()
  }, [
    inViewport,
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    fetchNextPage,
  ])

  return (
    <VersionsPageFrame
      organization={organization}
      title={
        <Text variant="heading-xxs" as="h1">
          Migrations
        </Text>
      }
    >
      {isLoadingError ? (
        <Alert
          variant="danger"
          title="Could not load migrations"
          actions={[{ text: 'Retry', onClick: () => refetch() }]}
        />
      ) : migrations && !migrations.length ? (
        <Text color="muted">No customers have been migrated yet</Text>
      ) : migrations ? (
        <>
          <MigrationsTable
            organization={organization}
            migrations={migrations}
          />
          <div ref={endRef} />
          {isFetchingNextPage ? (
            <Box justifyContent="center" paddingVertical="l">
              <Spinner />
            </Box>
          ) : isFetchNextPageError ? (
            <Alert
              variant="danger"
              title="Could not load more migrations"
              actions={[{ text: 'Retry', onClick: () => fetchNextPage() }]}
            />
          ) : null}
        </>
      ) : null}
    </VersionsPageFrame>
  )
}
