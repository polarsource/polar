import { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { cardStatusSummaryText } from './cardStatus'
import { SWITCH_INTRO } from './switchCopy'

const numberFormat = new Intl.NumberFormat('en-US')

export function SwitchSummary({
  report,
}: {
  report: schemas['MerchantMigrationCutoverReport']
}) {
  const toSwitch = Math.max(0, report.total - report.moved)
  const parts = [
    `${numberFormat.format(report.total)} imported`,
    `${numberFormat.format(report.moved)} switched`,
    `${numberFormat.format(toSwitch)} to switch`,
  ]
  const left = report.skipped + report.failed
  if (left > 0) {
    parts.push(`${numberFormat.format(left)} not switched`)
  }
  const cardSummary = cardStatusSummaryText(report.card_statuses ?? [])

  return (
    <Box flexDirection="column" rowGap="xs">
      <Text color="text-secondary">{SWITCH_INTRO}</Text>
      <Text fontSize={1} lineHeight="snug" fontVariantNumeric="tabular-nums">
        {parts.join('  ·  ')}
      </Text>
      {cardSummary && (
        <Box paddingTop="s">
          <Alert
            variant="warning"
            title="Some subscriptions can't be charged"
            description={cardSummary}
          />
        </Box>
      )}
    </Box>
  )
}
