import { Text, Tooltip, TooltipContent, TooltipTrigger } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Info } from '@polar-sh/orbit/icons'

export function RenewsHeader() {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Box
          display="inline-flex"
          alignItems="center"
          columnGap="xs"
          tabIndex={0}
        >
          <Text variant="caption" color="muted">
            Renews
          </Text>
          <Box color="text-secondary" display="inline-flex">
            <Info size={12} />
          </Box>
        </Box>
      </TooltipTrigger>
      <TooltipContent side="top" align="start">
        <Box maxWidth="16rem">
          <Text variant="caption">
            Estimated from your import. Polar reads the live renewal date from
            the source when you switch, so nobody is billed early.
          </Text>
        </Box>
      </TooltipContent>
    </Tooltip>
  )
}
