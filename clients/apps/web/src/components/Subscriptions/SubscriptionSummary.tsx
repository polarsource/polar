import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CatalogVersionLabel } from '@/components/Products/CatalogVersionLabel'
import { SubscriptionStatus } from './SubscriptionStatus'

// What is being paid, and the state it is in.
export const SubscriptionSummary = ({
  subscription,
  organization,
  showProduct = true,
  showStatus = true,
}: {
  subscription: schemas['Subscription']
  organization: schemas['Organization']
  // Off where the product is listed right under the summary.
  showProduct?: boolean
  // Off where the status has a row of its own under the summary.
  showStatus?: boolean
}) => {
  const {
    amount,
    currency,
    recurring_interval: interval,
    recurring_interval_count: count,
    product,
  } = subscription

  return (
    <Box
      alignItems="start"
      justifyContent="between"
      gap="m"
      paddingHorizontal="l"
      py="m"
    >
      <Box flexDirection="column" gap="xs" minWidth={0}>
        <Box alignItems="baseline" gap="s">
          <Heading level={6} fontVariantNumeric="tabular-nums">
            {formatCurrency('compact')(amount, currency)}
          </Heading>
          <Text color="text-secondary" textWrap="nowrap">
            per {count > 1 ? `${count} ${interval}s` : interval}
          </Text>
        </Box>
        {showProduct && (
          <Box alignItems="center" gap="s" minWidth={0}>
            <Text color="text-secondary" lineClamp={1}>
              {product.name}
            </Text>
            <CatalogVersionLabel
              organization={organization}
              version={product}
            />
          </Box>
        )}
      </Box>
      {showStatus && (
        <Box flexShrink={0}>
          <Text as="div">
            <SubscriptionStatus subscription={subscription} />
          </Text>
        </Box>
      )}
    </Box>
  )
}
