import { useTransactionsSummary } from '@/hooks/queries'
import { usePayoutAccountSetup } from '@/hooks/usePayoutAccountSetup'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Button, Heading, Skeleton, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

import React, { useCallback } from 'react'
import { useModal } from '../Modal/useModal'
import { Well, WellContent, WellFooter, WellHeader } from '../Shared/Well'
import { FeeCreditGrantsModal } from './FeeCreditGrantsModal'
import { HeldBalanceSummary } from './HeldBalanceSummary'
import WithdrawModal from './WithdrawModal'

interface AccountBalanceProps {
  account: schemas['Account']
  organization: schemas['Organization']
  onWithdrawSuccess?: (payoutId: string) => void
}

const AccountBalance: React.FC<AccountBalanceProps> = ({
  account,
  organization,
  onWithdrawSuccess: _onWithdrawSuccess,
}) => {
  const {
    data: summary,
    refetch: refetchBalance,
    isLoading,
  } = useTransactionsSummary(account.id)

  const {
    payoutAccount,
    managedByAnotherMember,
    openCreate,
    openManage,
    modals: payoutAccountModals,
  } = usePayoutAccountSetup(
    organization,
    `/dashboard/${organization.slug}/finance/payouts`,
  )

  const {
    isShown: isPayoutConfirmModalShown,
    show: showPayoutConfirmModal,
    hide: hidePayoutConfirmModal,
  } = useModal(false)
  const {
    isShown: isCreditGrantsModalShown,
    show: showCreditGrantsModal,
    hide: hideCreditGrantsModal,
  } = useModal(false)

  const onWithdrawSuccess = useCallback(
    (payoutId: string) => {
      refetchBalance()
      hidePayoutConfirmModal()
      if (_onWithdrawSuccess) {
        _onWithdrawSuccess(payoutId)
      }
    },
    [_onWithdrawSuccess, refetchBalance, hidePayoutConfirmModal],
  )

  const availableBalance = summary
    ? formatCurrency('accounting')(
        summary.available_balance.amount,
        summary.available_balance.currency,
      )
    : null

  return (
    <Box flexDirection={{ base: 'column', md: 'row' }} gap="2xl">
      <Well className="flex-1 justify-start rounded-2xl bg-gray-50 p-6">
        <WellHeader className="flex flex-row items-center justify-between gap-x-6">
          <Heading level={2} size="xxs">
            Available Balance
          </Heading>
          <Button className="self-start" onClick={showPayoutConfirmModal}>
            Withdraw
          </Button>
        </WellHeader>
        <WellContent>
          <Heading level={5}>
            {isLoading ? <Skeleton /> : availableBalance}
          </Heading>
        </WellContent>
        <WellFooter>
          <HeldBalanceSummary heldBalance={summary?.held_balance} />
        </WellFooter>
      </Well>
      <Well className="flex-1 justify-start rounded-2xl bg-gray-50 p-6">
        <WellHeader className="flex flex-row items-center justify-between gap-x-6">
          <Heading level={2} size="xxs">
            Fee Credits
          </Heading>
          <Button
            className="self-start"
            variant="secondary"
            onClick={showCreditGrantsModal}
          >
            View Grants
          </Button>
        </WellHeader>
        <WellContent>
          <Heading level={5}>
            {isLoading ? (
              <Skeleton />
            ) : (
              summary &&
              formatCurrency('accounting')(account.credit_balance, 'usd')
            )}
          </Heading>
        </WellContent>
        <WellFooter className="mt-auto">
          <Text color="text-secondary">
            Fees are first deducted from available credits.
          </Text>
        </WellFooter>
      </Well>
      <Well className="flex-1 justify-start rounded-2xl bg-gray-50 p-6">
        <WellHeader className="flex flex-row items-center justify-between gap-x-6">
          <Heading level={2} size="xxs">
            Payout Account
          </Heading>
          {payoutAccount || managedByAnotherMember ? (
            <Button
              className="self-start"
              variant="secondary"
              onClick={openManage}
            >
              Manage
            </Button>
          ) : (
            <Button className="self-start" onClick={openCreate}>
              Create
            </Button>
          )}
        </WellHeader>
        <WellContent>
          <Heading
            level={5}
            color={payoutAccount ? 'text-primary' : 'text-disabled'}
          >
            {!payoutAccount &&
            !managedByAnotherMember &&
            organization.payout_account_id != null ? (
              <Skeleton>—</Skeleton>
            ) : payoutAccount ? (
              payoutAccount.type[0].toUpperCase() + payoutAccount.type.slice(1)
            ) : (
              '—'
            )}
          </Heading>
        </WellContent>
        <WellFooter className="mt-auto">
          {payoutAccount ? (
            <Box alignItems="center" columnGap="m">
              <Text color="text-secondary">
                {payoutAccount.country.toUpperCase()} ·{' '}
                {payoutAccount.currency.toUpperCase()}
              </Text>
              <Box display="inline-flex" alignItems="center" columnGap="xs">
                <Box
                  display="block"
                  width={6}
                  height={6}
                  borderRadius="full"
                  backgroundColor={
                    payoutAccount.is_payout_ready
                      ? 'background-success'
                      : 'background-warning'
                  }
                />
                <Text
                  fontSize={1}
                  lineHeight="snug"
                  color={
                    payoutAccount.is_payout_ready
                      ? 'text-success'
                      : 'text-warning'
                  }
                >
                  {payoutAccount.is_payout_ready ? 'Ready' : 'Setup required'}
                </Text>
              </Box>
            </Box>
          ) : (
            <Text color="text-secondary">
              {managedByAnotherMember
                ? 'Connected by another member.'
                : 'No payout account configured.'}
            </Text>
          )}
        </WellFooter>
      </Well>
      <WithdrawModal
        organization={organization}
        account={account}
        isShown={isPayoutConfirmModalShown}
        hide={hidePayoutConfirmModal}
        onSuccess={onWithdrawSuccess}
      />
      <FeeCreditGrantsModal
        isShown={isCreditGrantsModalShown}
        hide={hideCreditGrantsModal}
      />
      {payoutAccountModals}
    </Box>
  )
}

export default AccountBalance
