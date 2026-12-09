import { Text, Tooltip, TooltipContent, TooltipTrigger } from '@polar-sh/orbit'
import { formatQuantity } from './meterDefinition'

// Billions and up read compact, so a number always fits its column whole.
// The exact amount, with its unit, is always a hover away.
const COMPACT_FROM = 1_000_000_000

export const MeterQuantity = ({
  value,
  unit,
  danger = false,
}: {
  value: number
  unit: string
  danger?: boolean
}) => (
  <Tooltip delayDuration={300}>
    <TooltipTrigger asChild>
      <span tabIndex={0}>
        <Text
          fontVariantNumeric="tabular-nums"
          textWrap="nowrap"
          color={danger ? 'text-danger' : 'text-primary'}
        >
          {formatQuantity(value, { compact: Math.abs(value) >= COMPACT_FROM })}
        </Text>
      </span>
    </TooltipTrigger>
    <TooltipContent side="top">
      <Text fontVariantNumeric="tabular-nums">
        {formatQuantity(value, { exact: true })} {unit}
      </Text>
    </TooltipContent>
  </Tooltip>
)
