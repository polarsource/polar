import { MeterSectionHeader } from '@/components/Meter/MeterSectionHeader'
import {
  CondensedTable,
  type CondensedTableColumn,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { Box } from '@polar-sh/orbit/Box'
import { type RowData } from '@tanstack/react-table'
import { type ReactNode } from 'react'

export const LIMIT = 10

export const STATUS = { width: 168 }
export const DATE = { width: 128 }
export const END = { width: 152, align: 'end' as const }

export const ProductSectionTable = <T extends RowData>({
  title,
  viewAll,
  columns,
  rows,
  getRowId,
  isLoading = false,
  empty,
}: {
  title: string
  viewAll?: { href: string; label: string }
  columns: CondensedTableColumn<T>[]
  rows: T[]
  getRowId: (row: T) => string
  isLoading?: boolean
  empty: ReactNode
}) => {
  const table = useCondensedTable({ columns, rows, getRowId })
  return (
    <Box flexDirection="column" rowGap="m">
      <Box flexDirection="column" paddingHorizontal="m">
        <MeterSectionHeader title={title} viewAll={viewAll} />
      </Box>
      <Box flexDirection="column">
        {(isLoading || rows.length > 0) && (
          <CondensedTableHeader table={table} inset="m" />
        )}
        {isLoading ? (
          <CondensedTableSkeleton table={table} inset="m" />
        ) : rows.length === 0 ? (
          empty
        ) : (
          <CondensedTable table={table} inset="m" navigable={false} />
        )}
      </Box>
    </Box>
  )
}

export const viewAll = (
  total: number | undefined,
  shown: number,
  href: string,
) =>
  total !== undefined && total > shown
    ? { href, label: `View all ${total.toLocaleString('en-US')}` }
    : undefined
