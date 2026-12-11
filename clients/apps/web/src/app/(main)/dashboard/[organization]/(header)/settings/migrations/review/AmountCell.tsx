import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReviewRow, rowAmount } from './reviewRows'

export function AmountCell({ row }: { row: ReviewRow }) {
  const amount = rowAmount(row)
  if (!amount) {
    return <Box />
  }
  return (
    <Box width="100%" justifyContent="end" alignItems="baseline" columnGap="xs">
      {amount.discounted && (
        <Text variant="caption" monospace tabularNums color="muted" lineThrough>
          {amount.money}
        </Text>
      )}
      <Text monospace tabularNums align="right">
        {amount.discounted ?? amount.money}
      </Text>
      {amount.interval && (
        <Text variant="caption" monospace color="muted">
          {amount.interval}
        </Text>
      )}
    </Box>
  )
}
