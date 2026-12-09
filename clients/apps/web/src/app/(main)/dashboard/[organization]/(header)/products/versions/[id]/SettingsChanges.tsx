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
      <Text color="text-secondary" lineClamp={1}>
        {fieldLabel(original.field)}
      </Text>
    ),
  },
  {
    id: 'before',
    header: 'Before',
    cell: ({ row: { original } }) => (
      <Text color="text-secondary" textDecoration="line-through">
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
      <Text fontSize={3} textWrap="pretty" as="h2">
        Organization settings
      </Text>
      <Box flexDirection="column">
        <CondensedTableHeader table={table} />
        <CondensedTable table={table} />
      </Box>
    </Box>
  )
}
