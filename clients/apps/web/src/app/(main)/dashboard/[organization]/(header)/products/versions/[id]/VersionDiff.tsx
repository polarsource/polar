import {
  CondensedTable,
  CondensedTableCell,
  CondensedTableExpanderCell,
  CondensedTableHeader,
  useCondensedTable,
  type CondensedTableColumn,
  type CondensedTableColumnMeta,
} from '@/components/Shared/CondensedTable'
import { StatusLabel } from '@/components/Shared/StatusIcon'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronDown } from '@polar-sh/orbit/icons'
import { useState, type ReactNode } from 'react'
import { CatalogEntityLink } from '../CatalogEntityLink'
import {
  Change,
  CollapsedLine,
  collapseUnchanged,
  diffItems,
  Line,
} from './diff'
import {
  benefitFields,
  customFieldFields,
  fieldLabel,
  isListField,
  meterFields,
  plural,
  productFields,
  valueFormatter,
} from './format'

type Config = schemas['ConfigExportDocument']
// Each side reads ids against its own config, so a meter whose unit changed keeps its old scale on the before side
type Format = Record<
  'before' | 'after',
  (field: string, value: unknown) => string
>

// The marks of the status icons, drawn on their own as thin strokes.
const signs: Partial<Record<string, { path: string; color: string }>> = {
  added: { path: 'M3.5 7h7M7 3.5v7', color: 'text-emerald-500' },
  removed: { path: 'M3.5 7h7', color: 'text-red-500' },
  changed: {
    path: 'M3.4 7.9c1.2-1.6 2.4-1.6 3.6-.9s2.4.7 3.6-.9',
    color: 'text-amber-500',
  },
}

const DiffSign = ({ change }: { change: string }) => {
  const sign = signs[change]
  if (!sign) return null
  return (
    <svg
      viewBox="0 0 14 14"
      fill="none"
      aria-hidden="true"
      className={`size-3.5 shrink-0 ${sign.color}`}
    >
      <path
        d={sign.path}
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

const changeStatus = {
  added: { label: 'Added', shape: 'plus', tone: 'green' },
  changed: { label: 'Changed', shape: 'tilde', tone: 'yellow' },
  removed: { label: 'Removed', shape: 'minus', tone: 'red' },
} as const

const FIELD_COLUMN: CondensedTableColumnMeta = { width: 128 }
const CHANGE_COLUMN: CondensedTableColumnMeta = { width: 110, align: 'end' }

// A field under an open item, on the table's columns but closer together
// than its rows. Its sign sits in the chevron's column.
const DiffLine = ({
  line,
  startsField,
  format,
  expanded = false,
  onToggle,
}: {
  line: Line | CollapsedLine
  startsField: boolean
  format: Format
  expanded?: boolean
  onToggle?: () => void
}) => {
  return (
    <Box
      alignItems="baseline"
      gap="l"
      paddingHorizontal="m"
      paddingVertical="xs"
    >
      <CondensedTableExpanderCell>
        {/* As tall as one line of text and at the top of the cell, so the sign
            stays beside the field's name when the value wraps. */}
        <Box alignSelf="start" alignItems="center">
          <Text as="span" aria-hidden>
            {'\u200b'}
          </Text>
          <DiffSign change={line.change} />
        </Box>
      </CondensedTableExpanderCell>
      <CondensedTableCell column={FIELD_COLUMN}>
        <Text color="muted" truncate>
          {line.change !== 'collapsed' || startsField
            ? fieldLabel(line.field)
            : null}
        </Text>
      </CondensedTableCell>
      <CondensedTableCell>
        {line.change === 'collapsed' ? (
          <button
            type="button"
            aria-expanded={expanded}
            onClick={onToggle}
            className="w-fit cursor-pointer text-left"
          >
            <Box
              as="span"
              color={{ base: 'text-secondary', hover: 'text-primary' }}
              transitionProperty="colors"
              transitionDuration="fast"
            >
              <Text as="span" color="inherit">
                {expanded ? 'Hide' : 'Show'}{' '}
                {plural(
                  line.lines.length,
                  `unchanged ${fieldLabel(line.field).toLowerCase()}`,
                )}
                <ToggleChevron expanded={expanded} />
              </Text>
            </Box>
          </button>
        ) : line.change === 'changed' ? (
          <Box alignItems="baseline" columnGap="s" minWidth={0} flexWrap="wrap">
            <Text color="muted">{format.before(line.field, line.before)}</Text>
            {/* The arrow stays with the new value, so it starts the second
                line when the two do not fit on one. */}
            <Box alignItems="baseline" columnGap="s" minWidth={0}>
              <Text color="muted">→</Text>
              <Text>{format.after(line.field, line.after)}</Text>
            </Box>
          </Box>
        ) : (
          <Text color={line.change === 'added' ? 'default' : 'muted'}>
            {line.change === 'removed'
              ? format.before(line.field, line.before)
              : format.after(line.field, line.after)}
          </Text>
        )}
      </CondensedTableCell>
    </Box>
  )
}

export const ToggleChevron = ({ expanded }: { expanded: boolean }) => (
  <span className="ml-1 inline-block align-middle">
    <Box
      as="span"
      display="block"
      color="text-tertiary"
      transform={expanded ? 'rotate(180deg)' : 'none'}
      transitionProperty="transform"
      transitionDuration="fast"
      ease="standard"
    >
      <ChevronDown size={14} strokeWidth={1.5} aria-hidden className="block" />
    </Box>
  </span>
)

export const Expandable = ({
  expanded,
  id,
  children,
}: {
  expanded: boolean
  id?: string
  children: React.ReactNode
}) => (
  <div
    id={id}
    inert={!expanded}
    className={`grid transition-[grid-template-rows] duration-[120ms] ease-[cubic-bezier(0.2,0,0,1)] motion-reduce:transition-none ${expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}
  >
    <Box
      flexDirection="column"
      minHeight={0}
      overflow="hidden"
      opacity={expanded ? 1 : 0}
      transitionProperty="opacity"
      transitionDuration="fast"
      ease="decelerate"
    >
      {children}
    </Box>
  </div>
)

const CollapsedLines = ({
  line,
  startsField,
  format,
}: {
  line: CollapsedLine
  startsField: boolean
  format: Format
}) => {
  const [expanded, setExpanded] = useState(false)
  return (
    <>
      <DiffLine
        line={line}
        startsField={startsField}
        format={format}
        expanded={expanded}
        onToggle={() => setExpanded((open) => !open)}
      />
      <Expandable expanded={expanded}>
        {line.lines.map((unchanged, index) => (
          <DiffLine
            key={index}
            line={unchanged}
            startsField={false}
            format={format}
          />
        ))}
      </Expandable>
    </>
  )
}

const DiffLines = ({ lines, format }: { lines: Line[]; format: Format }) =>
  collapseUnchanged(lines, isListField).map((line, index, rows) => {
    const startsField = rows[index - 1]?.field !== line.field
    return line.change === 'collapsed' ? (
      <CollapsedLines
        key={index}
        line={line}
        startsField={startsField}
        format={format}
      />
    ) : (
      <DiffLine
        key={index}
        line={line}
        startsField={startsField}
        format={format}
      />
    )
  })

const ItemName = ({
  name,
  removed,
  muted,
}: {
  name: string
  removed: boolean
  muted: boolean
}) => (
  <Text
    color={removed || muted ? 'muted' : 'default'}
    lineThrough={removed}
    truncate
  >
    {name}
  </Text>
)

type Row<T> = {
  key: string
  item: T
  change: Change | 'unchanged'
  lines: Line[]
}

// One kind of item as a table: what changed, each row opening to its fields,
// then the items left alone on request.
const DiffSection = <T extends { external_id: string }>({
  title,
  noun,
  before,
  after,
  nameField,
  link,
  format,
}: {
  title: string
  noun: string
  before: T[]
  after: T[]
  nameField: keyof T & string
  // The item as a link to its page, or nothing when it has none.
  link?: (externalId: string, name: string, muted: boolean) => ReactNode
  format: Format
}) => {
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const [showUnchanged, setShowUnchanged] = useState(false)
  const { entries, unchanged } = diffItems(before, after, nameField)
  const rows: Row<T>[] = [
    ...entries,
    ...(showUnchanged
      ? unchanged.map((item) => ({
          key: item.external_id,
          item,
          change: 'unchanged' as const,
          lines: [],
        }))
      : []),
  ]
  const columns: CondensedTableColumn<Row<T>>[] = [
    {
      id: 'name',
      header: 'Name',
      cell: ({ row: { original } }) => {
        const name = String(original.item[nameField])
        const removed = original.change === 'removed'
        const muted = original.change === 'unchanged'
        return (
          link?.(original.key, name, removed || muted) ?? (
            <ItemName name={name} removed={removed} muted={muted} />
          )
        )
      },
    },
    {
      id: 'change',
      header: 'Change',
      meta: CHANGE_COLUMN,
      cell: ({ row: { original } }) =>
        original.change === 'unchanged' ? null : (
          <StatusLabel {...changeStatus[original.change]} />
        ),
    },
  ]
  const table = useCondensedTable({
    columns,
    rows,
    getRowId: (row) => row.key,
  })
  // A changed item opens to what changed; an added or removed one lists
  // everything about it, so it waits to be asked.
  const isExpanded = (row: Row<T>) =>
    toggled[row.key] ?? row.change === 'changed'

  if (!entries.length && !unchanged.length) return null

  return (
    <Box as="section" flexDirection="column" rowGap="s">
      <Text variant="body" as="h2">
        {title}
      </Text>
      <Box flexDirection="column">
        <CondensedTableHeader table={table} expandable />
        <CondensedTable
          table={table}
          expansion={{
            canExpand: (row) => row.lines.length > 0,
            isExpanded,
            onToggle: (row) =>
              setToggled((current) => ({
                ...current,
                [row.key]: !isExpanded(row),
              })),
            render: (row) => <DiffLines lines={row.lines} format={format} />,
          }}
        />
        {unchanged.length ? (
          <button
            type="button"
            className="w-full cursor-pointer text-left"
            aria-expanded={showUnchanged}
            onClick={() => setShowUnchanged((shown) => !shown)}
          >
            <Box
              as="span"
              display="flex"
              alignItems="center"
              columnGap="l"
              paddingHorizontal="m"
              paddingVertical="s"
              color={{ base: 'text-secondary', hover: 'text-primary' }}
              transitionProperty="colors"
              transitionDuration="fast"
            >
              <Box as="span" display="block" width={16} flexShrink={0} />
              <Text as="span" color="inherit">
                {showUnchanged ? 'Hide' : 'Show'}{' '}
                {plural(unchanged.length, `unchanged ${noun}`)}
                <ToggleChevron expanded={showUnchanged} />
              </Text>
            </Box>
          </button>
        ) : null}
      </Box>
    </Box>
  )
}

export const VersionDiff = ({
  config,
  parentConfig,
  organization,
  productIds,
  benefitIds,
  meterIds,
}: {
  config: Config
  parentConfig?: Config
  organization: schemas['Organization']
  // Each kind's ids by external id, for the links to their pages.
  productIds: Map<string, string>
  benefitIds: Map<string, string>
  meterIds: Map<string, string>
}) => {
  const recurringIntervals = new Map(
    [...(parentConfig?.products ?? []), ...config.products].map((product) => [
      product.external_id,
      product.recurring_interval ?? null,
    ]),
  )
  const link = (
    resource: 'product' | 'benefit' | 'meter',
    ids: Map<string, string>,
    externalId: string,
    name: string,
    muted: boolean,
  ) => {
    const id = ids.get(externalId)
    return id ? (
      <CatalogEntityLink
        organization={organization}
        resource={resource}
        id={id}
        name={name}
        recurringInterval={
          resource === 'product'
            ? (recurringIntervals.get(externalId) ?? null)
            : undefined
        }
        muted={muted}
      />
    ) : null
  }
  const format = {
    before: valueFormatter(parentConfig ? [config, parentConfig] : [config]),
    after: valueFormatter(parentConfig ? [parentConfig, config] : [config]),
  }

  return (
    <div className="animate-in fade-in duration-200 ease-out">
      <Box flexDirection="column" rowGap="2xl">
        <DiffSection
          title="Products"
          noun="product"
          before={parentConfig?.products.map(productFields) ?? []}
          after={config.products.map(productFields)}
          nameField="name"
          link={(externalId, name, muted) =>
            link('product', productIds, externalId, name, muted)
          }
          format={format}
        />
        <DiffSection
          title="Benefits"
          noun="benefit"
          before={parentConfig?.benefits.map(benefitFields) ?? []}
          after={config.benefits.map(benefitFields)}
          nameField="description"
          link={(externalId, name, muted) =>
            link('benefit', benefitIds, externalId, name, muted)
          }
          format={format}
        />
        <DiffSection
          title="Meters"
          noun="meter"
          before={parentConfig?.meters.map(meterFields) ?? []}
          after={config.meters.map(meterFields)}
          nameField="name"
          link={(externalId, name, muted) =>
            link('meter', meterIds, externalId, name, muted)
          }
          format={format}
        />
        <DiffSection
          title="Custom fields"
          noun="custom field"
          before={parentConfig?.custom_fields?.map(customFieldFields) ?? []}
          after={config.custom_fields?.map(customFieldFields) ?? []}
          nameField="name"
          format={format}
        />
      </Box>
    </div>
  )
}
