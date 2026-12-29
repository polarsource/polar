'use client'

import { useCheckoutConfirmedRedirect } from '@/hooks/checkout'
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
import { Avatar, Button, SpinnerNoMargin, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import ShadowBox from '@polar-sh/ui/components/atoms/ShadowBox'
import { Elements, ElementsConsumer } from '@stripe/react-stripe-js'
import { Stripe } from '@stripe/stripe-js'
import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useMemo, useState } from 'react'
import LogoType from '../Brand/logos/LogoType'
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
  disabled?: boolean
  maxWaitingTimeMs?: number
}

export const CheckoutConfirmation = ({
  checkout: _checkout,
  embed,
  theme,
  locale = DEFAULT_LOCALE,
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
      checkoutConfirmedRedirect(checkout)
      return
    }

    checkoutEvents.on('checkout.updated', updateCheckout)
    return () => {
      checkoutEvents.off('checkout.updated', updateCheckout)
    }
  }, [
    disabled,
    router,
    checkout,
    status,
    checkoutEvents,
    updateCheckout,
    checkoutConfirmedRedirect,
  ])

  useEffect(() => {
    if (checkout.status === 'open' || checkout.status === 'succeeded') {
      return
    }
    const intervalId = setInterval(() => updateCheckout(), maxWaitingTimeMs)
    return () => clearInterval(intervalId)
  }, [checkout.status, maxWaitingTimeMs, updateCheckout])

  return (
    <Box minHeight="100vh" alignItems="center" justifyContent="center" p="l">
      <ShadowBox className="flex w-full max-w-xl flex-col items-center justify-between gap-y-12 p-8 md:p-16">
        <Box
          width="100%"
          maxWidth="28rem"
          flexDirection="column"
          alignItems="center"
          rowGap="2xl"
          textAlign="center"
        >
          <Avatar
            className="h-16 w-16"
            avatar_url={organization.avatar_url}
            name={organization.display_name}
          />
          <Box flexDirection="column" alignItems="center" rowGap="l">
            <Text as="h1" variant="heading-xs" weight="medium">
              {status === 'confirmed' &&
                t('checkout.confirmation.processingTitle')}
              {status === 'succeeded' &&
                t('checkout.confirmation.successTitle')}
              {status === 'failed' && t('checkout.confirmation.failedTitle')}
            </Text>
            <Text color="muted">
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
            </Text>
          </Box>
          {status === 'confirmed' && (
            <Box alignItems="center" justifyContent="center">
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
            </Box>
          )}
          {status === 'succeeded' && hasProductCheckout(checkout) && (
            <>
              {organization.has_hosted_portal && (
                <Button asChild>
                  <a
                    href={getCustomerPortalRequestPath(
                      organization.slug,
                      checkout.customer_email,
                    )}
                    target={embed ? '_blank' : undefined}
                    rel={embed ? 'noopener noreferrer' : undefined}
                  >
                    {t('checkout.confirmation.accessPurchase')}
                  </a>
                </Button>
              )}
              <Text variant="caption" color="muted">
                {t('checkout.footer.merchantOfRecord')}
              </Text>
            </>
          )}
        </Box>
        <Box
          alignItems="center"
          justifyContent="center"
          columnGap="m"
          color="text-secondary"
        >
          <Text variant="label" color="muted">
            {t('checkout.footer.poweredBy')}
          </Text>
          <LogoType className="h-5" />
        </Box>
      </ShadowBox>
    </Box>
  )
}
