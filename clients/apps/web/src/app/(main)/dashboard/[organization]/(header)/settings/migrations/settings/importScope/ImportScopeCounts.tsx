import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Package, TicketPercent, Users } from '@polar-sh/orbit/icons'
import { extraLabel, SCOPE_ENTITY_LABELS } from './importScopeCopy'

type Scope = schemas['MerchantMigrationImportScope']
type Source = schemas['MerchantMigrationSourcePlatform']
type ScopeCount = schemas['MerchantMigrationImportScopeCount']

const ICONS = { products: Package, customers: Users, discounts: TicketPercent }

const formatNumber = (count: number): string =>
  new Intl.NumberFormat('en-US').format(count)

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
        return (
          <Box
            key={count.entity}
            as="li"
            display="flex"
            alignItems="center"
            justifyContent="between"
            columnGap="m"
            paddingVertical="m"
            paddingHorizontal="l"
            borderTopWidth={index === 0 ? 0 : 1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Box alignItems="center" columnGap="s" minWidth={0}>
              <Box color="text-secondary" display="inline-flex">
                <Icon size={16} />
              </Box>
              <Text variant="label">{SCOPE_ENTITY_LABELS[count.entity]}</Text>
            </Box>
            <Box alignItems="baseline" columnGap="s">
              {scope === 'everything' && extra > 0 ? (
                <Text variant="caption" color="muted">
                  {`${formatNumber(count.subscriptions)} + ${formatNumber(extra)} ${extraLabel(count.entity, source)}`}
                </Text>
              ) : null}
              <Text variant="label">
                {formatNumber(
                  scope === 'everything'
                    ? count.everything
                    : count.subscriptions,
                )}
              </Text>
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
