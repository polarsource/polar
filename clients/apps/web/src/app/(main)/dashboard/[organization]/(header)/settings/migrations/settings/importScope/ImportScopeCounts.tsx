import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Package, TicketPercent, Users } from '@polar-sh/orbit/icons'
import { extraLabel, SCOPE_ENTITY_LABELS } from './importScopeCopy'

type Scope = schemas['MerchantMigrationImportScope']
type Source = schemas['MerchantMigrationSourcePlatform']
type ScopeCount = schemas['MerchantMigrationImportScopeCount']

const ICONS: Record<ScopeCount['entity'], typeof Package> = {
  products: Package,
  customers: Users,
  discounts: TicketPercent,
}

const formatNumber = (value: number): string =>
  new Intl.NumberFormat('en-US').format(value)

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
    >
      {counts.map((count, index) => {
        const Icon = ICONS[count.entity]
        const total =
          scope === 'everything' ? count.everything : count.subscriptions
        const extra = count.everything - count.subscriptions
        return (
          <Box
            key={count.entity}
            as="li"
            display="flex"
            alignItems="center"
            justifyContent="between"
            columnGap="m"
            paddingHorizontal="l"
            paddingVertical="m"
            borderTopWidth={index === 0 ? 0 : 1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Box alignItems="center" columnGap="s" minWidth={0}>
              <Box color="text-secondary" display="inline-flex">
                <Icon size={16} />
              </Box>
              <Text>{SCOPE_ENTITY_LABELS[count.entity]}</Text>
            </Box>
            <Box alignItems="center" columnGap="s">
              {scope === 'everything' && extra > 0 ? (
                <Text variant="caption" color="muted">
                  {`${formatNumber(count.subscriptions)} + ${formatNumber(extra)} ${extraLabel(count.entity, source)}`}
                </Text>
              ) : null}
              <Text weight="medium">{formatNumber(total)}</Text>
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
