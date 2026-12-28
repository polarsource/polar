import {
  CondensedTable,
  CondensedTableHeader,
  useCondensedTable,
  type CondensedTableColumn,
} from '@/components/Shared/CondensedTable'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { fieldLabel } from './format'

export type SettingChange = { field: string; before: string; after: string }

const COLUMNS: CondensedTableColumn<SettingChange>[] = [
  {
    id: 'setting',
    header: 'Setting',
    cell: ({ row: { original } }) => (
      <Text color="muted" truncate>
        {fieldLabel(original.field)}
      </Text>
    ),
  },
  {
    id: 'before',
    header: 'Before',
    cell: ({ row: { original } }) => (
      <Text color="muted" lineThrough>
        {original.before}
      </Text>
    ),
  },
  {
    id: 'after',
    header: 'After',
    cell: ({ row: { original } }) => <Text>{original.after}</Text>,
  },
]

const getRowId = (change: SettingChange) => change.field

// What publishing the draft would change in the organization's settings.
export const SettingsChanges = ({ changes }: { changes: SettingChange[] }) => {
  const table = useCondensedTable({
    columns: COLUMNS,
    rows: changes,
    getRowId,
  })
  return (
    <Box as="section" flexDirection="column" rowGap="s">
      <Text variant="body" as="h2">
        Organization settings
      </Text>
      <Box flexDirection="column">
        <CondensedTableHeader table={table} />
        <CondensedTable table={table} />
      </Box>
    </Box>
  )
}
