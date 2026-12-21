'use client'

import { formatFileSize } from '@/components/Chat/fileUtils'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { useAddMissingMigrationFile } from '@/hooks/queries/merchantMigrations'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChangeEvent, useRef, useState } from 'react'

export function MissingFileRow({
  migrationId,
  benefitId,
  name,
  size,
  onAdded,
}: {
  migrationId: string
  benefitId: string
  name: string
  size: number | null
  onAdded: () => void
}) {
  const organization = useDashboardOrganization()
  const input = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState(0)
  const add = useAddMissingMigrationFile(migrationId, organization)

  const onPick = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0]
    event.target.value = ''
    if (!picked) {
      return
    }
    setProgress(0)
    // Uploaded under the missing file's name, so it lands on its row whatever
    // the merchant's copy is called.
    const file = new File([picked], name, { type: picked.type })
    add.mutate(
      { benefitId, file, onProgress: setProgress },
      { onSuccess: onAdded },
    )
  }

  return (
    <Box
      as="li"
      display="flex"
      alignItems="center"
      columnGap="m"
      paddingVertical="s"
      borderBottomWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box flex={1} minWidth={0} flexDirection="column" rowGap="xs">
        <Box columnGap="s" alignItems="baseline" flexWrap="wrap">
          <Text>{name}</Text>
          {size !== null && (
            <Text variant="caption" color="muted">
              {formatFileSize(size)}
            </Text>
          )}
        </Box>
        {add.error && (
          <Text variant="caption" color="danger">
            {add.error.message}
          </Text>
        )}
      </Box>
      <input
        ref={input}
        type="file"
        hidden
        aria-label={`Upload ${name}`}
        onChange={onPick}
      />
      <Button
        size="sm"
        variant="secondary"
        disabled={add.isPending}
        onClick={() => input.current?.click()}
      >
        {add.isPending
          ? `Uploading ${Math.round(progress * 100)}%`
          : add.error
            ? 'Try again'
            : 'Upload'}
      </Button>
    </Box>
  )
}
