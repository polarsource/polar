'use client'

import { OrderSection } from '@/components/Orders/OrderSection'
import { toast } from '@/components/Toast/use-toast'
import { useBenefitFiles } from '@/hooks/queries/benefits'
import { useDownloadFile } from '@/hooks/queries/files'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { ArrowDownward } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import {
  Button,
  DataTable,
  formatNumber,
  Text,
  type DataTableColumnDef,
  type DataTablePaginationState,
} from '@polar-sh/orbit'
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
      variant="secondary"
      className="h-8 w-8"
      onClick={onDownload}
      loading={downloadFile.isPending}
      disabled={file.flagged_malicious_at !== null}
      aria-label={`Download ${file.name}`}
    >
      <ArrowDownward fontSize="inherit" />
    </Button>
  )
}

const columns: DataTableColumnDef<schemas['BenefitDownloadableFile']>[] = [
  {
    accessorKey: 'name',
    header: 'File',
    cell: ({ row: { original } }) => (
      <Box flexDirection="column" alignItems="start" rowGap="xs" minWidth={0}>
        <Text lineClamp={1}>{original.name}</Text>
        {original.flagged_malicious_at !== null && <FlaggedMaliciousStatus />}
      </Box>
    ),
  },
  {
    accessorKey: 'downloaders',
    header: () => (
      <Box width="100%" justifyContent="end">
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Downloaders
        </Text>
      </Box>
    ),
    size: 120,
    cell: ({ row: { original } }) => (
      <Box justifyContent="end">
        <Text color="text-secondary" fontVariantNumeric="tabular-nums">
          {formatNumber(original.downloaders)}
        </Text>
      </Box>
    ),
  },
  {
    accessorKey: 'downloads',
    header: () => (
      <Box width="100%" justifyContent="end">
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Downloads
        </Text>
      </Box>
    ),
    size: 120,
    cell: ({ row: { original } }) => (
      <Box justifyContent="end">
        <Text color="text-secondary" fontVariantNumeric="tabular-nums">
          {formatNumber(original.downloads)}
        </Text>
      </Box>
    ),
  },
  {
    accessorKey: 'size_readable',
    header: () => (
      <Box width="100%" justifyContent="end">
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Size
        </Text>
      </Box>
    ),
    size: 100,
    cell: ({ row: { original } }) => (
      <Box justifyContent="end">
        <Text color="text-secondary" fontVariantNumeric="tabular-nums">
          {original.size_readable}
        </Text>
      </Box>
    ),
  },
  {
    id: 'actions',
    header: () => null,
    size: 56,
    cell: ({ row: { original } }) => (
      <Box justifyContent="end">
        <DownloadFileButton file={original} />
      </Box>
    ),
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
  const [pagination, setPagination] = useState<DataTablePaginationState>({
    pageIndex: 0,
    pageSize: 20,
  })
  const { data, isLoading } = useBenefitFiles(
    benefit.id,
    {
      page: pagination.pageIndex + 1,
      limit: pagination.pageSize,
    },
    activeFileIds.length > 0,
  )
  const activeCount = data?.pagination.total_count ?? activeFileIds.length

  return (
    <OrderSection
      title="Files"
      description={
        <Text color="text-secondary">
          {activeCount} active
          {archivedCount > 0 ? `, ${archivedCount} archived` : ''}
        </Text>
      }
    >
      {activeFileIds.length === 0 ? (
        <Text color="text-secondary">No files uploaded yet</Text>
      ) : (
        <DataTable
          columns={columns}
          data={data?.items ?? []}
          isLoading={isLoading}
          rowCount={data?.pagination.total_count ?? 0}
          pageCount={data?.pagination.max_page ?? 1}
          pagination={pagination}
          onPaginationChange={setPagination}
        />
      )}
    </OrderSection>
  )
}
