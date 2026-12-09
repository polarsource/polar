import { schemas } from '@polar-sh/client'
import { formatNumber, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Package, TicketPercent, Users } from '@polar-sh/orbit/icons'
import { extraLabel, SCOPE_ENTITY_LABELS } from './importScopeCopy'

type Scope = schemas['MerchantMigrationImportScope']
type Source = schemas['MerchantMigrationSourcePlatform']
type ScopeCount = schemas['MerchantMigrationImportScopeCount']

const ICONS = { products: Package, customers: Users, discounts: TicketPercent }

const numberFormat = new Intl.NumberFormat('en-US')

export function ImportScopeCounts({
  counts,
  scope,
  source,
}: {
  counts: ScopeCount[]
  scope: Scope
  source: Source
}) {
  return (
    <Box
      as="ul"
      flexDirection="column"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      overflow="hidden"
    >
      {counts.map((count, index) => {
        const Icon = ICONS[count.entity]
        const extra = count.everything - count.subscriptions
        const total =
          scope === 'everything' ? count.everything : count.subscriptions
        return (
          <Box
            as="li"
            key={count.entity}
            display="flex"
            alignItems="center"
            justifyContent="between"
            columnGap="m"
            paddingHorizontal="l"
            paddingVertical="m"
            borderTopWidth={index === 0 ? 0 : 1}
            borderStyle="solid"
            borderColor="border-secondary"
          >
            <Box alignItems="center" columnGap="s" minWidth={0}>
              <Box color="text-secondary" display="inline-flex">
                <Icon size={16} />
              </Box>
              <Text>{SCOPE_ENTITY_LABELS[count.entity]}</Text>
            </Box>
            <Box alignItems="center" columnGap="m" minWidth={0}>
              {scope === 'everything' && extra > 0 ? (
                <Text
                  fontSize={1}
                  lineHeight="snug"
                  color="text-secondary"
                  lineClamp={1}
                >
                  {`${numberFormat.format(count.subscriptions)} + ${numberFormat.format(extra)} ${extraLabel(count.entity, source)}`}
                </Text>
              ) : null}
              <Box minWidth={56} justifyContent="end">
                <Text fontWeight="medium">{formatNumber(total)}</Text>
              </Box>
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
