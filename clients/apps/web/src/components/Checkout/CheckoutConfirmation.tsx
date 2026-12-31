'use client'

import {
  isCheckoutSuccessReported,
  useCheckoutConfirmedRedirect,
} from '@/hooks/checkout'
import { useCheckoutClientSSE } from '@/hooks/sse'
import { getServerURL } from '@/utils/api'
import { getSSRHeaders } from '@/utils/client'
import { getCustomerPortalRequestPath } from '@/utils/customerPortalPath'
import { hasProductCheckout } from '@polar-sh/checkout/guards'
import { createClient, unwrap, type schemas } from '@polar-sh/client'
import {
  DEFAULT_LOCALE,
  useTranslations,
  type AcceptedLocale,
} from '@polar-sh/i18n'
import { Avatar } from '@polar-sh/orbit'
import { Button } from '@polar-sh/orbit'
import ShadowBox from '@polar-sh/ui/components/atoms/ShadowBox'
import { Elements, ElementsConsumer } from '@stripe/react-stripe-js'
import { Stripe } from '@stripe/stripe-js'
import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useMemo, useState } from 'react'
import LogoType from '../Brand/logos/LogoType'
import { SpinnerNoMargin } from '@polar-sh/orbit'
import CheckoutBenefits from './CheckoutBenefits'
import CheckoutSeatInvitations from './CheckoutSeatInvitations'
import { loadPolarStripe } from '@/utils/stripe'

const stripePromise = loadPolarStripe()

const isIntegrationError = (
  // oxlint-disable-next-line typescript/no-explicit-any
  err: any,
): err is { name: 'IntegrationError'; message: string } =>
  err.name === 'IntegrationError'

const confirmNextAction = async (
  stripe: Stripe,
  clientSecret: string,
): Promise<boolean> => {
  try {
    const { paymentIntent, setupIntent } = await stripe.handleNextAction({
      clientSecret,
    })
    const currentIntentStatus = paymentIntent?.status || setupIntent?.status
    return currentIntentStatus === 'succeeded'
  } catch (err) {
    // Case where the intent is already confirmed, but we didn't receive the webhook update yet
    return isIntegrationError(err) && err.message.includes('requires_action')
  }
}

const StripeRequiresAction = ({
  stripe,
  checkout,
  locale = DEFAULT_LOCALE,
}: {
  stripe: Stripe | null
  checkout: schemas['CheckoutPublic']
  locale?: AcceptedLocale
}) => {
  const t = useTranslations(locale)
  const { intent_status, intent_client_secret } =
    checkout.payment_processor_metadata
  const [pendingHandling, setPendingHandling] = useState(
    intent_status === 'requires_action',
  )
  const [success, setSuccess] = useState(false)

  const onNextActionResult = useCallback((succeeded: boolean) => {
    if (succeeded) {
      setSuccess(true)
    }
    setPendingHandling(false)
  }, [])

  const handleNextAction = (stripe: Stripe) => {
    if (success || pendingHandling) {
      return
    }
    setPendingHandling(true)
    confirmNextAction(stripe, intent_client_secret).then(onNextActionResult)
  }

  useEffect(() => {
    if (!stripe || intent_status !== 'requires_action') {
      return
    }
    confirmNextAction(stripe, intent_client_secret).then(onNextActionResult)
  }, [stripe, intent_status, intent_client_secret, onNextActionResult])

  if (!stripe) {
    return null
  }

  if (!success && intent_status === 'requires_action') {
    return (
      <Button
        type="button"
        onClick={() => handleNextAction(stripe)}
        loading={pendingHandling}
      >
        {t('checkout.confirmation.confirmPayment')}
      </Button>
    )
  }

  return <SpinnerNoMargin className="h-8 w-8" />
}

export interface CheckoutConfirmationProps {
  checkout: schemas['CheckoutPublic']
  embed: boolean
  theme?: 'light' | 'dark'
  locale?: AcceptedLocale
  customerSessionToken?: string
  disabled?: boolean
  maxWaitingTimeMs?: number
}

export const CheckoutConfirmation = ({
  checkout: _checkout,
  embed,
  theme,
  locale = DEFAULT_LOCALE,
  customerSessionToken,
  disabled,
  maxWaitingTimeMs = 15000,
}: CheckoutConfirmationProps) => {
  const t = useTranslations(locale)
  const router = useRouter()
  const client = useMemo(
    () => createClient(getServerURL(), undefined, getSSRHeaders()),
    [],
  )
  const [checkout, setCheckout] = useState(_checkout)
  const { status, organization } = checkout
  const requiresPayingAppAction =
    checkout.payment_processor_metadata.intent_next_action_type ===
    'shared_payment_token_action'

  const updateCheckout = useCallback(async () => {
    try {
      const value = await unwrap(
        client.GET('/v1/checkouts/client/{client_secret}', {
          params: { path: { client_secret: checkout.client_secret } },
        }),
      )
      setCheckout(value)
    } catch {
      // Silently ignore - will retry on next interval/event
    }
  }, [client, checkout])
  const checkoutConfirmedRedirect = useCheckoutConfirmedRedirect(embed, theme)

  const checkoutEvents = useCheckoutClientSSE(checkout.client_secret)
  useEffect(() => {
    if (disabled) {
      return
    }

    // Checkout is back in open state, redirect to the checkout page
    if (status === 'open') {
      router.push(checkout.url)
      return
    }

    if (status === 'succeeded') {
      if (embed && isCheckoutSuccessReported(checkout)) {
        return
      }
      checkoutConfirmedRedirect(checkout, customerSessionToken)
      return
    }

    checkoutEvents.on('checkout.updated', updateCheckout)
    return () => {
      checkoutEvents.off('checkout.updated', updateCheckout)
    }
  }, [
    disabled,
    embed,
    router,
    checkout,
    status,
    checkoutEvents,
    updateCheckout,
    checkoutConfirmedRedirect,
    customerSessionToken,
  ])

  useEffect(() => {
    if (checkout.status === 'open' || checkout.status === 'succeeded') {
      return
    }
    const intervalId = setInterval(() => updateCheckout(), maxWaitingTimeMs)
    return () => clearInterval(intervalId)
  }, [checkout.status, maxWaitingTimeMs, updateCheckout])

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <ShadowBox className="flex w-full max-w-xl flex-col items-center justify-between gap-y-12 p-8 md:p-16">
        <div className="flex w-full max-w-md flex-col items-center gap-y-8 text-center">
          <Avatar
            className="h-16 w-16"
            avatar_url={organization.avatar_url}
            name={organization.display_name}
          />
          <div className="flex flex-col items-center gap-y-4">
            <h1 className="text-2xl font-medium">
              {status === 'confirmed' &&
                t('checkout.confirmation.processingTitle')}
              {status === 'succeeded' &&
                t('checkout.confirmation.successTitle')}
              {status === 'failed' && t('checkout.confirmation.failedTitle')}
            </h1>
            <p className="dark:text-polar-500 text-gray-500">
              {status === 'confirmed' &&
                t(
                  requiresPayingAppAction
                    ? 'checkout.confirmation.completeInPayingApp'
                    : 'checkout.confirmation.processingDescription',
                )}
              {status === 'succeeded' &&
                hasProductCheckout(checkout) &&
                t('checkout.confirmation.successDescription', {
                  product: checkout.product.name,
                })}
              {status === 'failed' &&
                t('checkout.confirmation.failedDescription')}
            </p>
          </div>
          {status === 'confirmed' && (
            <div className="flex items-center justify-center">
              {checkout.payment_processor === 'stripe' &&
              !requiresPayingAppAction ? (
                <Elements stripe={stripePromise}>
                  <ElementsConsumer>
                    {({ stripe }) => (
                      <StripeRequiresAction
                        stripe={stripe}
                        checkout={checkout}
                        locale={locale}
                      />
                    )}
                  </ElementsConsumer>
                </Elements>
              ) : (
                <SpinnerNoMargin className="h-8 w-8" />
              )}
            </div>
          )}
          {status === 'succeeded' && hasProductCheckout(checkout) && (
            <>
              {customerSessionToken ? (
                <CheckoutBenefits
                  checkout={checkout}
                  locale={locale}
                  customerSessionToken={customerSessionToken}
                  maxWaitingTimeMs={maxWaitingTimeMs}
                />
              ) : (
                embed &&
                organization.has_hosted_portal && (
                  <Button asChild>
                    <a
                      href={getCustomerPortalRequestPath(
                        organization.slug,
                        checkout.customer_email,
                      )}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {t('checkout.confirmation.accessPurchase')}
                    </a>
                  </Button>
                )
              )}
              {checkout.product_price.amount_type === 'seat_based' &&
                (checkout.seats ?? 0) > 1 && (
                  <CheckoutSeatInvitations
                    checkout={checkout}
                    customerSessionToken={customerSessionToken}
                  />
                )}
              <p className="dark:text-polar-500 text-center text-xs text-gray-500">
                {t('checkout.footer.merchantOfRecord')}
              </p>
            </>
          )}
        </div>
        <div className="dark:text-polar-500 flex w-full flex-row items-center justify-center gap-x-3 text-sm text-gray-500">
          <span>{t('checkout.footer.poweredBy')}</span>
          <LogoType className="h-5" />
        </div>
      </ShadowBox>
    </div>
  )
}
