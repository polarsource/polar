import { StatusLabel } from '@/components/Shared/StatusIcon'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronDown, ChevronRight } from '@polar-sh/orbit/icons'

type Change = 'added' | 'changed' | 'removed'

const STATUS = {
  added: { label: 'Added', shape: 'plus', tone: 'green' },
  changed: { label: 'Changed', shape: 'tilde', tone: 'yellow' },
  removed: { label: 'Removed', shape: 'minus', tone: 'red' },
} as const

const SIGNS: Record<Change, { path: string; color: string }> = {
  added: { path: 'M3.5 7h7M7 3.5v7', color: 'text-emerald-500' },
  removed: { path: 'M3.5 7h7', color: 'text-red-500' },
  changed: {
    path: 'M3.4 7.9c1.2-1.6 2.4-1.6 3.6-.9s2.4.7 3.6-.9',
    color: 'text-amber-500',
  },
}

const Sign = ({ change }: { change: Change }) => (
  <svg
    viewBox="0 0 14 14"
    fill="none"
    aria-hidden="true"
    className={`size-3.5 shrink-0 ${SIGNS[change].color}`}
  >
    <path
      d={SIGNS[change].path}
      stroke="currentColor"
      strokeWidth="1.25"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

interface Field {
  change: Change
  label: string
  before?: string
  after?: string
}

export interface DiffItem {
  name: string
  change: Change
  fields?: Field[]
}

const Gutter = ({ children }: { children?: React.ReactNode }) => (
  <Box width={16} flexShrink={0} alignItems="center" justifyContent="center">
    {children}
  </Box>
)

const FieldLine = ({ field }: { field: Field }) => (
  <Box alignItems="center" gap="l" paddingVertical="xs">
    <Gutter>
      <Sign change={field.change} />
    </Gutter>
    <Box width={{ base: 72, md: 112 }} flexShrink={0}>
      <Text color="muted" truncate>
        {field.label}
      </Text>
    </Box>
    <Box alignItems="baseline" columnGap="s" minWidth={0} flexWrap="wrap">
      {field.before ? <Text color="muted">{field.before}</Text> : null}
      {field.before && field.after ? <Text color="muted">→</Text> : null}
      {field.after ? <Text>{field.after}</Text> : null}
    </Box>
  </Box>
)

/** One kind of item in a version, the way the dashboard lists it: each row a change, an open row its fields. */
export const DiffTable = ({
  title,
  items,
}: {
  title: string
  items: DiffItem[]
}) => (
  <Box flexDirection="column" rowGap="s" minWidth={0}>
    <Text>{title}</Text>
    <Box flexDirection="column">
      {items.map((item) => {
        const Chevron = item.fields ? ChevronDown : ChevronRight
        return (
          <Box
            key={item.name}
            flexDirection="column"
            paddingVertical="s"
            borderTopWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Box alignItems="center" gap="l" paddingVertical="xs">
              <Gutter>
                <Box as="span" display="inline-flex" color="text-secondary">
                  <Chevron size={16} aria-hidden />
                </Box>
              </Gutter>
              <Box flexGrow={1} minWidth={0}>
                <Text
                  color={item.change === 'removed' ? 'muted' : 'default'}
                  truncate
                >
                  {item.name}
                </Text>
              </Box>
              <StatusLabel {...STATUS[item.change]} />
            </Box>
            {item.fields?.map((field) => (
              <FieldLine key={field.label} field={field} />
            ))}
          </Box>
        )
      })}
    </Box>
  </Box>
)
