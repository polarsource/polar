import AccessRestricted from '@/components/Finance/AccessRestricted'
import { useHasPermission } from '@/hooks/permissions'
import { useOrganizationEmail } from '@/hooks/queries'
import { usePayoutEstimate, usePayouts } from '@/hooks/queries/payouts'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { permissionDeniedMessage } from '@/utils/permissions'
import { ArrowOutwardOutlined } from '@polar-sh/orbit/icons'
import {
  ClientResponseError,
  isValidationError,
  schemas,
} from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Button, Modal, Spinner as SpinnerNoMargin } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { DetailRow } from '../Shared/DetailRow'
import { SupportEmailBlocker } from './SupportEmailBlocker'
import { toast } from '../Toast/use-toast'

const COOLDOWN_PAYOUT_STATUSES: schemas['PayoutStatus'][] = [
  'pending',
  'in_transit',
  'succeeded',
  'failed',
  'held',
]

const MAX_TIMEOUT_MS = 2 ** 31 - 1

const getEstimateErrorMessage = (error: Error): string | null => {
  const detail =
    error instanceof ClientResponseError ? error.error.detail : undefined
  if (isValidationError(detail)) {
    return 'An error occurred while trying to compute the processing fees. Please try again later.'
  }
  return typeof detail === 'string' ? detail : null
}

interface WithdrawModalProps {
  organization: schemas['Organization']
  account: schemas['Account']
  isShown: boolean
  hide: () => void
  onSuccess?: (payoutId: string) => void
}

const WithdrawModal: React.FC<WithdrawModalProps> = ({
  organization,
  account,
  isShown,
  hide,
  onSuccess,
}) => {
  const canManageFinance = useHasPermission(organization.id, 'finance:manage')
  const canWithdraw = useMemo(
    () => organization.capabilities.payouts,
    [organization.capabilities.payouts],
  )
  const { data: supportEmail } = useOrganizationEmail(organization.id)
  const supportEmailVerified = supportEmail?.verified === true

  const {
    data: latestPayouts,
    isPending,
    isFetching,
  } = usePayouts(canManageFinance ? account.id : undefined, {
    limit: 1,
    sorting: ['-created_at'],
    status: COOLDOWN_PAYOUT_STATUSES,
  })

  const nextPayoutAt = useMemo(() => {
    const latest = latestPayouts?.items?.[0]
    if (!latest) {
      return null
    }
    return new Date(
      new Date(latest.created_at).getTime() + account.payout_interval * 1000,
    )
  }, [latestPayouts, account.payout_interval])

  const nextPayoutTime = nextPayoutAt?.getTime() ?? null
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (nextPayoutTime === null || nextPayoutTime <= now) {
      return
    }
    const timeout = setTimeout(
      () => setNow(Date.now()),
      Math.min(nextPayoutTime - Date.now(), MAX_TIMEOUT_MS),
    )
    return () => clearTimeout(timeout)
  }, [nextPayoutTime, now])

  const isPayoutIntervalLimited =
    nextPayoutTime !== null && nextPayoutTime > now

  const canEstimatePayout =
    canManageFinance &&
    canWithdraw &&
    supportEmailVerified &&
    !isPayoutIntervalLimited
  const {
    data: estimate,
    error: estimateError,
    isFetching: isFetchingEstimate,
  } = usePayoutEstimate(organization.id, {
    enabled: isShown && !isFetching && canEstimatePayout,
  })
  const payoutEstimate =
    canEstimatePayout && !isFetchingEstimate ? estimate : undefined
  const errorMessage =
    canEstimatePayout && estimateError
      ? getEstimateErrorMessage(estimateError)
      : null

  const [loading, setLoading] = useState(false)
  const onConfirm = useCallback(async () => {
    setLoading(true)
    const { data, error } = await api.POST('/v1/payouts/', {
      body: { organization_id: organization.id },
    })
    setLoading(false)

    if (error) {
      toast({
        title: 'Withdrawal Failed',
        description: `Error initiating withdrawal: ${extractApiErrorMessage(error)}`,
      })
      return
    }

    toast({
      title: 'Withdrawal Initiated',
      description: `Withdrawal initiated successfully`,
    })

    onSuccess?.(data.id)
    getQueryClient().invalidateQueries({ queryKey: ['payouts'] })
  }, [organization, onSuccess])

  return (
    <Modal
      title="Withdraw Balance"
      className="min-w-100"
      isShown={isShown}
      hide={hide}
      modalContent={
        !canManageFinance ? (
          <Box flex={1} flexDirection="column" alignItems="center" padding="xl">
            <AccessRestricted
              message={permissionDeniedMessage('finance:manage')}
            />
          </Box>
        ) : isPending ? (
          <div className="flex flex-col items-center justify-between overflow-auto p-6">
            <SpinnerNoMargin />
          </div>
        ) : (
          <div className="overflow-auto p-6">
            {!canWithdraw && (
              <div className="flex flex-col gap-6">
                <p>
                  Withdrawals are currently unavailable for your organization.
                  If you have any questions, please reach out to our support
                  team.
                </p>
                <p>
                  <a
                    href="https://polar.sh/docs/merchant-of-record/account-reviews"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <Button
                      variant="default"
                      className="flex flex-row items-center"
                    >
                      <span>Learn more</span>
                      <ArrowOutwardOutlined
                        className="ml-2"
                        fontSize="inherit"
                      />
                    </Button>
                  </a>
                </p>
              </div>
            )}

            {canWithdraw && supportEmail && !supportEmail.verified && (
              <SupportEmailBlocker
                organization={organization}
                email={supportEmail.email}
                hide={hide}
              />
            )}

            {canWithdraw && isPayoutIntervalLimited && nextPayoutAt && (
              <div className="flex flex-col gap-6">
                <p>
                  You&apos;ve recently requested a payout. The next one can be
                  requested at{' '}
                  <FormattedDateTime
                    datetime={nextPayoutAt}
                    resolution="time"
                  />
                  .
                </p>
                <div className="flex flex-row gap-x-4">
                  <Button variant="default" onClick={hide}>
                    Close
                  </Button>
                </div>
              </div>
            )}

            {errorMessage && (
              <div className="flex flex-col gap-8">
                <p className="text-black dark:text-white">{errorMessage}</p>
                <div className="flex flex-row gap-x-4">
                  <Button variant="default" onClick={hide}>
                    Close
                  </Button>
                </div>
              </div>
            )}
            {payoutEstimate && !isPayoutIntervalLimited && (
              <div className="flex flex-col gap-8">
                <div className="flex flex-col gap-8">
                  <div className="flex flex-col gap-2">
                    <h1 className="text-2xl">Withdraw your balance</h1>
                    <p className="dark:text-polar-500 text-gray-500">
                      You&apos;re about to withdraw your balance to your bank
                      account.
                    </p>
                  </div>

                  <div className="flex flex-col">
                    <DetailRow
                      label="Gross Amount"
                      valueClassName="justify-end"
                      value={formatCurrency('accounting')(
                        payoutEstimate.gross_amount,
                        'usd',
                      )}
                    />
                    <DetailRow
                      label="Fees Amount"
                      valueClassName="justify-end"
                      value={formatCurrency('accounting')(
                        payoutEstimate.fees_amount,
                        'usd',
                      )}
                    />
                    <DetailRow
                      label="Net Amount"
                      valueClassName="justify-end"
                      value={formatCurrency('accounting')(
                        payoutEstimate.net_amount,
                        'usd',
                      )}
                    />
                  </div>
                </div>
                <div className="flex flex-row gap-x-4">
                  <Button
                    variant="default"
                    onClick={onConfirm}
                    loading={loading}
                    disabled={loading}
                  >
                    Confirm
                  </Button>
                  <Button variant="ghost" onClick={hide}>
                    Cancel
                  </Button>
                </div>
              </div>
            )}
          </div>
        )
      }
    />
  )
}

export default WithdrawModal
