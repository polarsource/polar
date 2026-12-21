'use client'

import { SectionTable } from '@/components/Shared/SectionTable'
import {
  type CondensedTableColumn,
  CondensedTableEmpty,
} from '@/components/Shared/CondensedTable'
import { toast } from '@/components/Toast/use-toast'
import { useBenefitFiles } from '@/hooks/queries/benefits'
import { useDownloadFile } from '@/hooks/queries/files'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { ArrowDownward, File } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useCallback, useState } from 'react'
import { FlaggedMaliciousStatus } from './FlaggedMaliciousStatus'

const DownloadFileButton = ({
  file,
}: {
  file: schemas['BenefitDownloadableFile']
}) => {
  const downloadFile = useDownloadFile(file.id, (fileDownload) => {
    window.location.href = fileDownload.download.url
  })

  const onDownload = useCallback(() => {
    const showFailure = (reason: string) =>
      toast({
        title: 'File download failed',
        description: `Error downloading file ${file.name}: ${reason}`,
      })

    downloadFile
      .mutateAsync()
      .then((response) => {
        if (response.error) {
          showFailure(extractApiErrorMessage(response.error))
        }
      })
      .catch(() => {
        showFailure('Please try again later')
      })
  }, [downloadFile, file.name])

  return (
    <Button
      size="icon"
      variant="ghost"
      className="h-7 w-7"
      onClick={onDownload}
      loading={downloadFile.isPending}
      disabled={file.flagged_malicious_at !== null}
      aria-label={`Download ${file.name}`}
    >
      <ArrowDownward fontSize="inherit" />
    </Button>
  )
}

const NUMBER = { width: 112, align: 'end' as const }

const columns: CondensedTableColumn<schemas['BenefitDownloadableFile']>[] = [
  {
    id: 'name',
    header: 'File',
    meta: { grow: 1, minWidth: 140, skeleton: [160, 120, 180] },
    cell: ({ row: { original } }) => (
      <Box
        alignItems="center"
        columnGap="m"
        rowGap="xs"
        flexWrap="wrap"
        minWidth={0}
      >
        <Text truncate>{original.name}</Text>
        {original.flagged_malicious_at !== null && <FlaggedMaliciousStatus />}
      </Box>
    ),
  },
  {
    id: 'downloaders',
    header: 'Downloaders',
    meta: { ...NUMBER, skeleton: [32, 24] },
    cell: ({ row: { original } }) => (
      <Text color="muted" formatter="number" tabularNums>
        {original.downloaders}
      </Text>
    ),
  },
  {
    id: 'downloads',
    header: 'Downloads',
    meta: { ...NUMBER, skeleton: [32, 40] },
    cell: ({ row: { original } }) => (
      <Text color="muted" formatter="number" tabularNums>
        {original.downloads}
      </Text>
    ),
  },
  {
    id: 'size',
    header: 'Size',
    meta: { ...NUMBER, skeleton: [48, 56] },
    cell: ({ row: { original } }) => (
      <Text color="muted" tabularNums>
        {original.size_readable}
      </Text>
    ),
  },
  {
    id: 'actions',
    header: '',
    meta: { width: 32, align: 'end' },
    cell: ({ row: { original } }) => <DownloadFileButton file={original} />,
  },
]

export const DownloadablesSection = ({
  benefit,
}: {
  benefit: schemas['BenefitDownloadables']
}) => {
  const { files, archived } = benefit.properties
  const activeFileIds = files.filter((id) => !archived[id])
  const archivedCount = files.length - activeFileIds.length
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = useBenefitFiles(
    benefit.id,
    { page, limit: 20 },
    activeFileIds.length > 0,
  )
  const activeCount = data?.pagination.total_count ?? activeFileIds.length

  return (
    <SectionTable
      title="Files"
      aside={
        <Text color="muted" tabularNums>
          {activeCount} active
          {archivedCount > 0 ? `, ${archivedCount} archived` : ''}
        </Text>
      }
      columns={columns}
      rows={data?.items ?? []}
      getRowId={(file) => file.id}
      isLoading={isLoading}
      pagination={{
        page,
        totalPages: data?.pagination.max_page ?? 1,
        onPageChange: setPage,
      }}
      empty={
        <CondensedTableEmpty
          icon={File}
          title={isError ? 'Files failed to load' : 'No files uploaded yet'}
        />
      }
    />
  )
}
