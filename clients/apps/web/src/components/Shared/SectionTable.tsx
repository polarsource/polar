import { SectionHeader } from './SectionHeader'
import { Pagination } from '@/components/Products/Benefits/components/Pagination'
import {
  CondensedTable,
  type CondensedTableColumn,
  type CondensedTableExpansion,
  CondensedTableHeader,
  CondensedTableSkeleton,
  condensedTableMinWidth,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type RowData } from '@tanstack/react-table'
import { type ReactNode } from 'react'

export const LIMIT = 10

export const STATUS = { width: 168 }
export const DATE = { width: 128 }
export const END = { width: 152, align: 'end' as const }
export const AMOUNT = { width: 104, align: 'end' as const }

export const SectionTabs = <T extends string>({
  label,
  tabs,
  value,
  onChange,
}: {
  label: string
  tabs: readonly T[]
  value: T
  onChange: (tab: T) => void
}) => (
  <Box role="group" aria-label={label} columnGap="l">
    {tabs.map((tab) => (
      <button
        key={tab}
        type="button"
        aria-pressed={tab === value}
        className="cursor-pointer"
        onClick={() => onChange(tab)}
      >
        <Text variant="body" color={tab === value ? undefined : 'muted'}>
          {tab}
        </Text>
      </button>
    ))}
  </Box>
)

export const SectionTable = <T extends RowData>({
  title,
  titleSlot,
  viewAll,
  aside,
  columns,
  rows,
  getRowId,
  isLoading = false,
  empty,
  onSelect,
  canSelect,
  selectedId,
  expansion,
  pagination,
}: {
  title: string
  titleSlot?: ReactNode
  viewAll?: { href: string; label: string }
  aside?: ReactNode
  columns: CondensedTableColumn<T>[]
  rows: T[]
  getRowId: (row: T) => string
  isLoading?: boolean
  empty: ReactNode
  onSelect?: (id: string) => void
  canSelect?: (row: T) => boolean
  selectedId?: string | null
  expansion?: CondensedTableExpansion<T>
  pagination?: {
    page: number
    totalPages: number
    onPageChange: (page: number) => void
  }
}) => {
  const table = useCondensedTable({ columns, rows, getRowId })
  const hasLines = isLoading || rows.length > 0
  return (
    <Box flexDirection="column" rowGap="m">
      <SectionHeader
        title={title}
        titleSlot={titleSlot}
        viewAll={viewAll}
        aside={aside}
      />
      <Box flexDirection="column" overflowX="auto">
        <Box
          flexDirection="column"
          minWidth={hasLines ? condensedTableMinWidth(columns) : undefined}
        >
          {hasLines && (
            <CondensedTableHeader
              table={table}
              inset="m"
              expandable={expansion !== undefined}
            />
          )}
          {isLoading ? (
            <CondensedTableSkeleton
              table={table}
              inset="m"
              expandable={expansion !== undefined}
            />
          ) : rows.length === 0 ? (
            empty
          ) : (
            <CondensedTable
              table={table}
              inset="m"
              navigable={false}
              onSelect={onSelect}
              canSelect={canSelect}
              selectedId={selectedId}
              expansion={expansion}
            />
          )}
        </Box>
      </Box>
      {pagination && pagination.totalPages > 1 && (
        <Box justifyContent="end" paddingHorizontal="m">
          <Pagination {...pagination} />
        </Box>
      )}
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
