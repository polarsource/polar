import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowDownRight, ArrowUpRight, Minus } from '@polar-sh/orbit/icons'

// How usage compares with the period before: an arrow for the direction and
// the change in plain text.
export const Delta = ({
  current,
  previous,
  label,
}: {
  current: number
  previous: number
  label: string
}) => {
  if (previous === 0) {
    return (
      <Text color="text-secondary">
        {current === 0 ? 'No usage' : 'New'} vs {label}
      </Text>
    )
  }
  const change = (current - previous) / previous
  const Icon = change > 0 ? ArrowUpRight : change < 0 ? ArrowDownRight : Minus
  return (
    <Box alignItems="center" gap="xs">
      <span
        className={
          change > 0
            ? 'text-emerald-500'
            : change < 0
              ? 'text-red-500'
              : 'dark:text-polar-500 text-gray-400'
        }
      >
        <Icon className="size-4" />
      </span>
      <Text fontVariantNumeric="tabular-nums">
        {Math.abs(change * 100).toFixed(
          change !== 0 && Math.abs(change) < 0.1 ? 1 : 0,
        )}
        %
      </Text>
      <Text color="text-secondary">vs {label}</Text>
    </Box>
  )
}
