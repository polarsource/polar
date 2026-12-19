'use client'

import {
  CondensedTableCell,
  CondensedTableLine,
} from '@/components/Shared/CondensedTable'
import { CatalogKeyRow } from '@/utils/catalogKeys'
import { schemas } from '@polar-sh/client'
import { Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  BadgeCheck,
  Gauge,
  type LucideIcon,
  Package,
  Pencil,
} from '@polar-sh/orbit/icons'

export const KEY_WIDTH = 280

const ICONS: Record<schemas['CatalogResource'], LucideIcon> = {
  product: Package,
  benefit: BadgeCheck,
  meter: Gauge,
}

const FIELD_CLASS =
  'h-8 rounded-lg border-gray-200 bg-transparent px-[11px] font-mono text-sm shadow-none md:text-[13px] dark:border-polar-700 dark:bg-transparent aria-invalid:border-red-500 dark:aria-invalid:border-red-500'

export const KeyRow = ({
  row,
  value,
  error,
  editing,
  onChange,
  onEdit,
  onDone,
  onCancel,
}: {
  row: CatalogKeyRow
  value: string
  error?: string
  editing: boolean
  onChange: (value: string) => void
  onEdit: () => void
  onDone: () => void
  onCancel: () => void
}) => {
  const Icon = ICONS[row.resource]
  const locked = row.externalId !== null
  const errorText = error && (
    <Text variant="caption" color="danger">
      {error}
    </Text>
  )
  const line = (
    <CondensedTableLine inset="m" desktopOnly={false} minHeight={48}>
      <CondensedTableCell>
        <Box alignItems="center" gap="s" minWidth={0}>
          <Box
            as="span"
            display="inline-flex"
            color="text-secondary"
            flexShrink={0}
          >
            <Icon size={16} strokeWidth={1.5} aria-hidden />
          </Box>
          <Text truncate>{row.name}</Text>
          {row.detail && (
            <Text color="muted" wrap="nowrap">
              {row.detail}
            </Text>
          )}
        </Box>
      </CondensedTableCell>
      <CondensedTableCell column={{ width: KEY_WIDTH }}>
        {editing ? (
          <Box flexDirection="column" rowGap="xs" width="100%">
            <Input
              className={FIELD_CLASS}
              aria-label={`Key for ${row.name}`}
              aria-invalid={error !== undefined}
              spellCheck={false}
              autoFocus
              onFocus={(event) => event.target.select()}
              onBlur={onDone}
              onKeyDown={(event) => {
                if (event.key === 'Enter') onDone()
                if (event.key === 'Escape') onCancel()
              }}
              value={value}
              onChange={(event) => onChange(event.target.value)}
            />
            {errorText}
          </Box>
        ) : (
          <Box
            alignItems="center"
            justifyContent="between"
            gap="s"
            width="100%"
            paddingLeft="m"
          >
            <Box flexDirection="column" minWidth={0}>
              <Text
                monospace
                truncate
                color={error ? 'danger' : locked ? 'muted' : undefined}
              >
                {value}
              </Text>
              {errorText}
            </Box>
            {!locked && (
              <Pencil
                aria-hidden
                className="dark:text-polar-500 size-3.5 shrink-0 text-gray-500 opacity-0 transition-opacity duration-[120ms] ease-out group-hover/row:opacity-100 group-focus-visible/row:opacity-100"
              />
            )}
          </Box>
        )}
      </CondensedTableCell>
    </CondensedTableLine>
  )

  if (locked || editing) {
    return <div className="group/row">{line}</div>
  }
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={`Change the key for ${row.name}`}
      onClick={onEdit}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        onEdit()
      }}
      className="group/row dark:hover:bg-polar-800/50 cursor-pointer hover:bg-gray-50"
    >
      {line}
    </div>
  )
}
