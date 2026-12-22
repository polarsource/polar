'use client'

import { DISTINCT_ID_COOKIE } from '@/experiments/constants'
import { useCheckoutConfirmedRedirect } from '@/hooks/checkout'
import { usePostHog } from '@/hooks/posthog'
import { useTrackCheckoutOpened } from '@/hooks/queries/checkouts'
import {
  isExpiredCheckoutError,
  isOrderSummaryCollapsible,
} from '@/utils/checkout'
import { getResizedImage } from '@/utils/getResizedImage'
import { loadCheckoutStripe } from '@/utils/stripe'
import { ArrowLeft } from '@polar-sh/orbit/icons'
import {
  CheckoutForm,
  CheckoutHeroPrice,
  CheckoutPricingBreakdown,
  CheckoutProductSwitcher,
  CheckoutPWYWForm,
  CheckoutSeatSelector,
  CheckoutUnitSelector,
} from '@polar-sh/checkout/components'
import {
  getSeatPrice,
  getUnitPrice,
  hasProductCheckout,
  type ProductCheckoutPublic,
} from '@polar-sh/checkout/guards'
import { useCheckoutFulfillmentListener } from '@polar-sh/checkout/hooks'
import {
  NextActionError,
  useCheckout,
  useCheckoutForm,
} from '@polar-sh/checkout/providers'
import type { schemas } from '@polar-sh/client'
import { AcceptedLocale } from '@polar-sh/i18n'
import { Alert, Avatar } from '@polar-sh/orbit'
import ShadowBox from '@polar-sh/ui/components/atoms/ShadowBox'
import { getThemePreset } from '@polar-sh/ui/hooks/theming'
import type { Stripe, StripeElements } from '@stripe/stripe-js'
import * as Sentry from '@sentry/nextjs'
import { useTheme } from 'next-themes'
import Link from 'next/link'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CheckoutCollapsibleOrderSummary } from './CheckoutCollapsibleOrderSummary'
import { CheckoutDiscountInput } from './CheckoutDiscountInput'
import { CheckoutOrderSummary } from './CheckoutOrderSummary'

const PaymentNotReadyBanner = ({
  reason,
  organizationName,
}: {
  reason: schemas['OrganizationPaymentUnavailableReason']
  organizationName: string
}) => {
  const isTestMode = reason === 'test_mode'

  return (
    <Alert
      variant={isTestMode ? 'info' : 'danger'}
      title={
        isTestMode
          ? `${organizationName} is in test mode`
          : 'Payments are currently unavailable'
      }
      description={
        isTestMode ? (
          <p>
            You can test checkout with free products or 100% discount orders.
          </p>
        ) : (
          `${organizationName} doesn't allow payments.`
        )
      }
    />
  )
}

export interface CheckoutProps {
  embed?: boolean
  theme?: 'light' | 'dark'
  locale?: AcceptedLocale
}

const Checkout = ({
  embed: _embed,
  theme: _theme,
  locale: _locale,
}: CheckoutProps) => {
  const { client } = useCheckout()
  const {
    checkout,
    form,
    update: _update,
    confirm: _confirm,
    loading: confirmLoading,
    loadingLabel,
    isUpdatePending,
  } = useCheckoutForm()
  const embed = _embed === true
  const { resolvedTheme } = useTheme()
  const theme = _theme || (resolvedTheme as 'light' | 'dark')
  const locale: AcceptedLocale = _locale || 'en'
  const posthog = usePostHog()

  const collapsedOrderSummary =
    hasProductCheckout(checkout) && isOrderSummaryCollapsible(checkout)

  const { mutate: trackCheckoutOpened } = useTrackCheckoutOpened(
    checkout.client_secret,
  )
  const openedTrackedRef = useRef(false)
  useEffect(() => {
    if (openedTrackedRef.current) return
    openedTrackedRef.current = true

    posthog.capture('storefront:checkout:page:view', {
      checkout_id: checkout.id,
      locale,
    })

    const cookies = document.cookie.split(';')
    const distinctIdCookie = cookies.find((c) =>
      c.trim().startsWith(`${DISTINCT_ID_COOKIE}=`),
    )
    const distinctId = distinctIdCookie?.split('=')[1]?.trim()

    trackCheckoutOpened(distinctId)
  }, [trackCheckoutOpened, posthog, checkout.id, locale])

  const themePreset = getThemePreset(theme)

  const paymentUnavailableReason =
    checkout.organization.payment_unavailable_reason
  const disableCheckout =
    paymentUnavailableReason === 'denied' ||
    (paymentUnavailableReason !== null && checkout.is_payment_form_required)

  useEffect(() => {
    if (paymentUnavailableReason !== null) {
      posthog.capture('storefront:subscriptions:payment_not_ready:view', {
        organization_slug: checkout.organization.slug,
        payment_unavailable_reason: paymentUnavailableReason,
        product_id: checkout.product_id,
      })
    }
  }, [
    paymentUnavailableReason,
    checkout.organization.slug,
    checkout.product_id,
    posthog,
  ])

  const [fullLoading, setFullLoading] = useState(false)
  const loading = useMemo(
    () => confirmLoading || fullLoading,
    [confirmLoading, fullLoading],
  )
  const [listenFulfillment, fullfillmentLabel] = useCheckoutFulfillmentListener(
    client,
    checkout,
  )
  const label = useMemo(
    () => fullfillmentLabel || loadingLabel,
    [fullfillmentLabel, loadingLabel],
  )
  const checkoutConfirmedRedirect = useCheckoutConfirmedRedirect(
    embed,
    theme,
    listenFulfillment,
  )

  const update = useCallback(
    async (data: schemas['CheckoutUpdatePublic']) => {
      try {
        return await _update(data)
      } catch (error) {
        if (isExpiredCheckoutError(error)) {
          window.location.reload()
        }
        throw error
      }
    },
    [_update],
  )

  const confirm = useCallback(
    async (
      data: schemas['CheckoutConfirmStripe'],
      stripe: Stripe | null,
      elements: StripeElements | null,
    ) => {
      setFullLoading(true)
      let confirmedCheckout: schemas['CheckoutPublicConfirmed']
      try {
        confirmedCheckout = await _confirm(data, stripe, elements)
      } catch (error) {
        if (error instanceof NextActionError) {
          // Only codes and IDs: the intent's payment method carries billing details
          const { type, code, decline_code, payment_intent } = error.stripeError
          Sentry.captureMessage(`Stripe next action failed: ${code}`, {
            level: 'warning',
            tags: {
              stripe_error_code: code,
              stripe_decline_code: decline_code,
            },
            extra: {
              checkout_id: checkout.id,
              error_type: type,
              payment_intent_id: payment_intent?.id,
              payment_intent_status: payment_intent?.status,
              last_payment_error_code: payment_intent?.last_payment_error?.code,
            },
          })
        }
        if (isExpiredCheckoutError(error)) {
          window.location.reload()
        }
        setFullLoading(false)
        throw error
      }

      await checkoutConfirmedRedirect(
        confirmedCheckout,
        confirmedCheckout.customer_session_token,
      )

      return confirmedCheckout
    },
    [_confirm, checkoutConfirmedRedirect, checkout.id],
  )

  if (embed) {
    return (
      <ShadowBox className="dark:md:bg-polar-900 flex flex-col gap-y-12 divide-gray-200 overflow-hidden rounded-3xl md:bg-white dark:divide-transparent">
        {paymentUnavailableReason !== null && (
          <PaymentNotReadyBanner
            reason={paymentUnavailableReason}
            organizationName={checkout.organization.display_name}
          />
        )}
        {hasProductCheckout(checkout) && (
          <>
            <CheckoutProductSwitcher
              checkout={checkout}
              update={
                update as (
                  data: schemas['CheckoutUpdatePublic'],
                ) => Promise<ProductCheckoutPublic>
              }
              themePreset={themePreset}
              locale={locale}
            />
            {checkout.product_price.amount_type === 'custom' && (
              <CheckoutPWYWForm
                checkout={checkout}
                update={update}
                productPrice={
                  checkout.product_price as schemas['ProductPriceCustom']
                }
                locale={locale}
              />
            )}
          </>
        )}
        <CheckoutForm
          form={form}
          checkout={checkout}
          update={update}
          confirm={confirm}
          loading={loading}
          loadingLabel={label}
          theme={theme}
          themePreset={themePreset}
          disabled={disableCheckout}
          isUpdatePending={isUpdatePending}
          locale={locale}
          loadStripe={loadCheckoutStripe}
          embed
          beforeSubmit={
            hasProductCheckout(checkout) && !checkout.is_free_product_price ? (
              <div className="flex flex-col gap-4">
                {!!getSeatPrice(checkout) && (
                  <CheckoutSeatSelector
                    checkout={checkout}
                    updateCheckout={update}
                    locale={locale}
                  />
                )}
                {!!getUnitPrice(checkout) && (
                  <CheckoutUnitSelector
                    checkout={checkout}
                    updateCheckout={update}
                    locale={locale}
                  />
                )}
                {checkout.active_trial_interval &&
                  checkout.active_trial_interval_count && (
                    <>
                      <CheckoutHeroPrice checkout={checkout} locale={locale} />
                      <hr className="dark:border-polar-700 border-gray-200" />
                    </>
                  )}
                <CheckoutPricingBreakdown checkout={checkout} locale={locale} />
                <CheckoutDiscountInput
                  checkout={checkout}
                  update={update}
                  locale={locale}
                />
              </div>
            ) : undefined
          }
        />
      </ShadowBox>
    )
  }

  const orgHeader = (
    <div className="flex flex-row items-center gap-x-4">
      {checkout.return_url && (
        <Link
          href={checkout.return_url}
          className="dark:text-polar-500 text-gray-600"
        >
          <ArrowLeft size={20} className="rtl:-scale-x-100" />
        </Link>
      )}
      <div className="flex flex-row items-center gap-x-2">
        <Avatar
          avatar_url={getResizedImage(checkout.organization.avatar_url, 24)}
          name={checkout.organization.display_name}
          className="h-6 w-6"
          width={24}
          height={24}
        />
        <span className="text-sm dark:text-white">
          {checkout.organization.display_name}
        </span>
      </div>
    </div>
  )

  return (
    <div className="md:grid md:min-h-screen md:grid-cols-2">
      <div className="md:flex md:justify-end">
        <div className="mx-auto flex w-full max-w-[480px] flex-col gap-y-6 px-4 py-6 pb-0 md:mx-0 md:py-12 md:ps-4 md:pe-12">
          {orgHeader}
          {collapsedOrderSummary && hasProductCheckout(checkout) ? (
            <CheckoutCollapsibleOrderSummary
              checkout={checkout}
              update={update}
              themePreset={themePreset}
              locale={locale}
            />
          ) : (
            <div className="flex flex-col gap-y-8 md:sticky md:top-8">
              {hasProductCheckout(checkout) && (
                <CheckoutOrderSummary
                  checkout={checkout}
                  update={update}
                  themePreset={themePreset}
                  locale={locale}
                />
              )}
            </div>
          )}
        </div>
      </div>
      <div className="dark:md:bg-polar-900 md:bg-white">
        <div className="mx-auto flex w-full max-w-[480px] flex-col gap-y-8 px-4 py-6 md:mx-0 md:py-12 md:ps-12 md:pe-4">
          {paymentUnavailableReason !== null && (
            <PaymentNotReadyBanner
              reason={paymentUnavailableReason}
              organizationName={checkout.organization.display_name}
            />
          )}
          <CheckoutForm
            form={form}
            checkout={checkout}
            update={update}
            confirm={confirm}
            loading={loading}
            loadingLabel={label}
            theme={theme}
            themePreset={themePreset}
            disabled={disableCheckout}
            isUpdatePending={isUpdatePending}
            locale={locale}
            loadStripe={loadCheckoutStripe}
            webMCP
          />
        </div>
      </div>
    </div>
  )
}

export default Checkout
