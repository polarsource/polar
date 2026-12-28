'use client'

import { EmptyState } from '@/components/Shared/EmptyState'
import { useCatalogs } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Alert } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { HistoryRounded } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

const BESIDE_LIST = '(min-width: 768px)'

// Opens the first version in the list. Phones show the list alone here, so
// they stay put.
export const VersionsIndex = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const router = useRouter()
  const { data, isError, refetch } = useCatalogs(organization.id, 1, 1)
  const firstId = data?.items[0]?.id

  useEffect(() => {
    if (!firstId) return
    const besideList = window.matchMedia(BESIDE_LIST)
    const openFirst = () => {
      if (besideList.matches) {
        router.replace(
          `/dashboard/${organization.slug}/products/versions/${firstId}`,
        )
      }
    }
    openFirst()
    besideList.addEventListener('change', openFirst)
    return () => besideList.removeEventListener('change', openFirst)
  }, [firstId, organization.slug, router])

  if (isError) {
    return (
      <Box paddingTop="2xl">
        <Alert
          variant="danger"
          title="Could not load versions"
          actions={[{ text: 'Retry', onClick: () => refetch() }]}
        />
      </Box>
    )
  }
  if (!data || firstId) return null

  return (
    <Box flexDirection="column" justifyContent="center" height="100%">
      <EmptyState
        icon={<HistoryRounded />}
        title="No versions yet"
        description="Apply your config to save a draft, then publish it to create a version."
      />
    </Box>
  )
}
