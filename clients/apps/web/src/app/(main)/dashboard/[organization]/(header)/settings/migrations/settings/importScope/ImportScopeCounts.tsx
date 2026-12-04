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
      flexDirection="column"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      {counts.map((count, index) => {
        const Icon = ICONS[count.entity]
        const extra = count.everything - count.subscriptions
        return (
          <Box
            key={count.entity}
            alignItems="center"
            justifyContent="between"
            columnGap="m"
            paddingVertical="m"
            paddingHorizontal="l"
            borderTopWidth={index === 0 ? 0 : 1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Box alignItems="center" columnGap="s">
              <Box color="text-secondary" display="inline-flex">
                <Icon size={16} />
              </Box>
              <Text variant="label">{SCOPE_ENTITY_LABELS[count.entity]}</Text>
            </Box>
            <Box alignItems="center" columnGap="s">
              {scope === 'everything' && extra > 0 ? (
                <Text variant="caption" color="muted">
                  {numberFormat.format(count.subscriptions)} +{' '}
                  {numberFormat.format(extra)}{' '}
                  {extraLabel(count.entity, source)}
                </Text>
              ) : null}
              <Text variant="label">{numberFormat.format(count[scope])}</Text>
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
