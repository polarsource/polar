import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'
import { CopyButton } from './CopyButton'

const LEVEL_INDENT = { 0: 'none', 1: 's', 2: 'l' } as const

export const Field = ({
  label,
  copyValue,
  level = 0,
  children,
}: {
  label: string
  copyValue?: string
  level?: 0 | 1 | 2
  children: ReactNode
}) => (
  <div className="group">
    <Box alignItems="center" gap="m" minHeight={26}>
      <Box width={84} flexShrink={0} paddingLeft={LEVEL_INDENT[level]}>
        <Text color="muted" wrap={level ? 'nowrap' : undefined}>
          {label}
        </Text>
      </Box>
      <Box minWidth={0} flexGrow={1}>
        {children}
      </Box>
      {copyValue && (
        <div className="opacity-0 group-focus-within:opacity-100 group-hover:opacity-100">
          <CopyButton value={copyValue} label={`Copy ${label.toLowerCase()}`} />
        </div>
      )}
    </Box>
  </div>
)
