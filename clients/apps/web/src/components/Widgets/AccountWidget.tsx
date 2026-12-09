import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { useOrganizationAccount, useTransactionsSummary } from '@/hooks/queries'
import { usePayouts } from '@/hooks/queries/payouts'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { PayoutStatusIcon } from '@/components/Payouts/PayoutStatus'
import { ClientResponseError } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { WidgetContainer } from './WidgetContainer'
import { WidgetLink } from './WidgetLink'
import { WidgetGuard, WidgetRestricted } from './WidgetGuard'

export interface AccountWidgetProps {
  className?: string
}

const WIDGET_TITLE = 'Available balance'

export const AccountWidget = ({ className }: AccountWidgetProps) => (
  <WidgetGuard
    permission="finance:read"
    title={WIDGET_TITLE}
    className={className}
  >
    <AccountWidgetContent className={className} />
  </WidgetGuard>
)

const AccountWidgetContent = ({ className }: AccountWidgetProps) => {
  const org = useDashboardOrganization()

  const { data: account, error: accountError } = useOrganizationAccount(org.id)
  const { data: summary } = useTransactionsSummary(account?.id ?? '')
  const { data: payouts } = usePayouts(account?.id, {
    limit: 10,
    sorting: ['-created_at'],
  })

  // The permission is granted, but the account can still 403 for reasons
  // RBAC doesn't cover.
  if (
    accountError instanceof ClientResponseError &&
    accountError.response.status === 403
  ) {
    return (
      <WidgetRestricted
        permission="finance:read"
        title={WIDGET_TITLE}
        className={className}
      />
    )
  }

  const allPayouts = payouts?.items ?? []
  const availableBalance = formatCurrency('compact')(
    summary?.available_balance.amount ?? 0,
    summary?.available_balance.currency ?? 'usd',
  )

  return (
    <WidgetContainer
      title={WIDGET_TITLE}
      headline={
        <Heading level={4} fontWeight="book">
          {availableBalance}
        </Heading>
      }
      action={<WidgetLink href={`/dashboard/${org.slug}/finance`} />}
      className={className}
    >
      {allPayouts.length > 0 ? (
        <Box flexDirection="column" paddingBottom="m">
          {allPayouts.map((payout) => (
            <Box
              key={payout.id}
              alignItems="center"
              justifyContent="between"
              columnGap="m"
              paddingVertical="s"
              borderTopWidth={1}
              borderStyle="solid"
              borderColor="border-secondary"
            >
              <Box alignItems="center" columnGap="m" minWidth={0}>
                <PayoutStatusIcon payout={payout} />
                <Text fontVariantNumeric="tabular-nums">
                  {formatCurrency('compact')(payout.amount, payout.currency)}
                </Text>
              </Box>
              <EventTimestamp timestamp={payout.created_at} muted align="end" />
            </Box>
          ))}
        </Box>
      ) : (
        <Box
          flex={1}
          flexDirection="column"
          justifyContent="end"
          rowGap="xs"
          paddingBottom="xl"
        >
          <Text>No payouts yet</Text>
          <Text color="text-secondary">
            You may only withdraw funds above $10.
          </Text>
        </Box>
      )}
    </WidgetContainer>
  )
}
