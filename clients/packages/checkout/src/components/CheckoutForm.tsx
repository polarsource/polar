'use client'

import type { schemas } from '@polar-sh/client'
import { enums } from '@polar-sh/client'
import { useTranslations, type AcceptedLocale } from '@polar-sh/i18n'
import { MandateText } from './MandateText'
import { Button } from './ui/Button'
import CountryPicker from './ui/CountryPicker'
import CountryStatePicker, {
  COUNTRIES_WITH_FIXED_STATE_OPTIONS,
} from './ui/CountryStatePicker'
import { usesStateLabel } from '@polar-sh/ui/lib/states'
import { Input } from './ui/Input'
import { Checkbox } from './ui/Checkbox'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { ThemingPresetProps } from '@polar-sh/ui/hooks/theming'
import { cn } from '@polar-sh/ui/lib/utils'
import {
  Elements,
  ElementsConsumer,
  PaymentElement,
} from '@stripe/react-stripe-js'
import {
  loadStripe,
  Stripe,
  StripeElements,
  StripeElementsOptionsMode,
  StripePaymentElementChangeEvent,
} from '@stripe/stripe-js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  UseFormReturn,
  WatchObserver,
  useWatch,
  useFormState,
} from 'react-hook-form'
import { hasProductCheckout } from '../guards'
import { useDebouncedCallback } from '../hooks/debounce'
import {
  type CheckoutSubmitResult,
  errorDetail,
  flattenFormErrors,
  useCheckoutWebMCP,
} from '../hooks/webmcp'
import { isDisplayedField, isRequiredField } from '../utils/address'
import { isTemporaryDiscount } from '../utils/discount'
import { convertLocaleToStripeElementLocale } from '../utils/locale'
import {
  isShownToBuyer,
  useCheckoutForm,
} from '../providers/CheckoutFormProvider'
import CustomFieldInput from './CustomFieldInput'
import PolarLogo from './PolarLogo'
import { CheckoutBanner } from './CheckoutBanner'
import XIcon from './icons/XIcon'

const WALLET_PAYMENT_METHODS = ['apple_pay', 'google_pay', 'link']
const DEFAULT_PAYMENT_METHOD_ORDER = ['apple_pay', 'google_pay', 'card']
const KRW_PAYMENT_METHOD_ORDER = [
  'kr_card',
  'kakao_pay',
  'naver_pay',
  'samsung_pay',
  'payco',
  ...DEFAULT_PAYMENT_METHOD_ORDER,
]

type ContactField = 'customer_email' | 'customer_name'

interface BaseCheckoutFormProps {
  form: UseFormReturn<schemas['CheckoutUpdatePublic']>
  checkout: schemas['CheckoutPublic']
  confirm: (
    data: schemas['CheckoutConfirmStripe'],
  ) => Promise<schemas['CheckoutPublicConfirmed']>
  update: (
    data: schemas['CheckoutUpdatePublic'],
  ) => Promise<schemas['CheckoutPublic']>
  loading: boolean
  loadingLabel: string | undefined
  disabled?: boolean
  isUpdatePending?: boolean
  locale?: AcceptedLocale
  isWalletPayment?: boolean
  isPaymentFormReady?: boolean
  isPaymentFormComplete?: boolean
  focusPaymentForm?: (options: { clear: boolean }) => boolean
  beforeSubmit?: React.ReactNode
  embed?: boolean
  webMCP?: boolean
}

const BaseCheckoutForm = ({
  form,
  checkout,
  confirm,
  update,
  loading,
  loadingLabel,
  disabled,
  isUpdatePending,
  children,
  locale: localeProp,
  isWalletPayment,
  isPaymentFormReady = true,
  isPaymentFormComplete = false,
  focusPaymentForm,
  beforeSubmit,
  embed,
  webMCP = false,
}: React.PropsWithChildren<BaseCheckoutFormProps>) => {
  const interval = hasProductCheckout(checkout)
    ? checkout.product.recurring_interval
    : null
  const { control, handleSubmit, watch, clearErrors, resetField, getValues } =
    form
  const { errors } = useFormState({ control })

  const { trialUnavailable } = useCheckoutForm()

  const discount = checkout.discount
  const isDiscountWithoutCode = discount && discount.code === null

  const { is_business_customer: isBusinessCustomer } = checkout

  const locale: AcceptedLocale = localeProp || 'en'

  const t = useTranslations(locale)

  const country = useWatch({
    control,
    name: 'customer_billing_address.country',
  })
  const billingAddressChanged = useRef(false)
  const sendBillingAddress = useCallback(async () => {
    const customerBillingAddress = getValues('customer_billing_address')
    if (!billingAddressChanged.current || !customerBillingAddress?.country) {
      return
    }
    billingAddressChanged.current = false
    clearErrors('customer_billing_address')
    try {
      await update({
        customer_billing_address: {
          ...customerBillingAddress,
          country: customerBillingAddress.country,
        },
      })
    } catch {
      /* API errors handled by provider */
    }
  }, [getValues, clearErrors, update])
  // Catches values filled without a blur, e.g. browser autofill
  const debouncedSendBillingAddress = useDebouncedCallback(
    sendBillingAddress,
    1000,
  )

  const watcher: WatchObserver<schemas['CheckoutUpdatePublic']> = useCallback(
    async (value, { name }) => {
      if (!name) {
        return
      }

      let payload: schemas['CheckoutUpdatePublic'] = {}
      // Update country, reset state when switching between select and free-text
      if (name === 'customer_billing_address.country') {
        const { customer_billing_address: customerBillingAddress } = value
        if (customerBillingAddress && customerBillingAddress.country) {
          const newCountry = customerBillingAddress.country
          const previousCountryHasFixedStates =
            !!country && COUNTRIES_WITH_FIXED_STATE_OPTIONS.includes(country)
          const nextCountryHasFixedStates =
            COUNTRIES_WITH_FIXED_STATE_OPTIONS.includes(newCountry)
          if (
            country !== newCountry &&
            (previousCountryHasFixedStates || nextCountryHasFixedStates)
          ) {
            resetField('customer_billing_address.state', { defaultValue: '' })
          }
          clearErrors('customer_billing_address')
          payload = {
            ...payload,
            customer_billing_address: {
              country: newCountry,
            },
          }
          if (checkout.customer_tax_id || value.customer_tax_id) {
            clearErrors('customer_tax_id')
            payload.customer_tax_id = null
            resetField('customer_tax_id', { defaultValue: '' })
          }
        }
      } else if (name.startsWith('customer_billing_address')) {
        billingAddressChanged.current = true
        const { country: addressCountry, state } =
          value.customer_billing_address ?? {}
        const isPickedState =
          name === 'customer_billing_address.state' &&
          !!state &&
          !!addressCountry &&
          COUNTRIES_WITH_FIXED_STATE_OPTIONS.includes(addressCountry)
        if (isPickedState) {
          await sendBillingAddress()
        } else {
          debouncedSendBillingAddress()
        }
        return
      }

      if (Object.keys(payload).length === 0) {
        return
      }

      try {
        await update(payload)
      } catch {
        /* API errors handled by provider */
      }
    },
    [
      checkout,
      clearErrors,
      country,
      resetField,
      update,
      sendBillingAddress,
      debouncedSendBillingAddress,
    ],
  )

  const captureContact = useCallback(
    async (name: ContactField, value: string) => {
      const contact = value.trim()
      if (!contact || checkout[name] === contact) {
        return
      }
      clearErrors(name)
      try {
        await update({ [name]: contact })
      } catch {
        /* API errors handled by provider */
      }
    },
    [checkout, update, clearErrors],
  )

  const discountCode = useWatch({ control, name: 'discount_code' })

  useEffect(() => {
    if (!discountCode && !checkout.discount) {
      clearErrors('discount_code')
    }
  }, [discountCode, checkout.discount, clearErrors])

  const updateBusinessCustomer = useCallback(
    async (isBusinessCustomer: boolean) => {
      try {
        await update({ is_business_customer: isBusinessCustomer })
      } catch {
        /* API errors handled by provider */
      }
    },
    [update],
  )

  useEffect(() => {
    const subscription = watch(watcher)
    return () => subscription.unsubscribe()
  }, [watch, watcher])

  const taxId = useWatch({ control, name: 'customer_tax_id' })
  const addTaxID = useCallback(async () => {
    if (!taxId) {
      return
    }
    clearErrors('customer_tax_id')
    try {
      await update({ customer_tax_id: taxId })
    } catch {
      /* API errors handled by provider */
    }
  }, [update, taxId, clearErrors])
  const clearTaxId = useCallback(async () => {
    clearErrors('customer_tax_id')
    try {
      await update({ customer_tax_id: null })
      resetField('customer_tax_id')
    } catch {
      /* API errors handled by provider */
    }
  }, [update, clearErrors, resetField])

  const onSubmit = async (data: schemas['CheckoutUpdatePublic']) => {
    // Don't send undefined/null data in the custom field object to please the SDK
    const cleanedFieldData = data.custom_field_data
      ? Object.fromEntries(
          Object.entries(data.custom_field_data).filter(
            ([, value]) => value !== undefined && value !== null,
          ),
        )
      : {}

    if (
      data.discount_code === '' ||
      // Avoid overwriting a programmatically set discount without a code.
      (!data.discount_code && isDiscountWithoutCode)
    ) {
      delete data.discount_code
    }

    try {
      await confirm({
        ...data,
        locale: localeProp,
        custom_field_data: cleanedFieldData,
      })
    } catch (error) {
      if (!isShownToBuyer(error)) {
        throw error
      }
      return error
    }
  }

  // Server errors are re-checked by the server on confirm; letting them gate
  // the submit would leave the buyer stuck if nothing clears them.
  const submit: typeof handleSubmit = (onValid, onInvalid) => (event) => {
    clearErrors()
    return handleSubmit(onValid, onInvalid)(event)
  }

  const submitForAgent = async (): Promise<CheckoutSubmitResult> => {
    let result: CheckoutSubmitResult = {
      status: 'failed',
      message: 'The checkout was not submitted',
    }
    await submit(
      async (data) => {
        const error = await onSubmit(data)
        result = error
          ? {
              status: 'failed',
              message: errorDetail(error) || 'The payment failed',
            }
          : { status: 'confirmed' }
      },
      (errors) => {
        result = { status: 'invalid', errors: flattenFormErrors(errors) }
      },
    )()
    return result
  }

  useCheckoutWebMCP({
    enabled: webMCP && !embed && !disabled,
    checkout,
    form,
    update,
    submit: submitForAgent,
    focusPaymentForm,
    isPaymentFormReady,
    isPaymentFormComplete,
  })

  const validTaxID = !!checkout.customer_tax_id

  // Make sure to clear the discount code field if the discount is removed by the API
  useEffect(() => {
    if (!checkout.discount) {
      resetField('discount_code')
    }
  }, [checkout, resetField])

  const checkoutLabel = useMemo(() => {
    if (checkout.active_trial_interval) {
      return t('checkout.cta.startTrial')
    }

    if (checkout.is_payment_form_required) {
      return interval
        ? t('checkout.cta.subscribeNow')
        : t('checkout.cta.payNow')
    }

    return t('checkout.cta.getFree')
  }, [checkout, interval, t])

  const isShortUSBillingAddress =
    checkout.customer_billing_address?.country === 'US' &&
    !isDisplayedField(checkout.billing_address_fields.line1)

  return (
    <div
      className={cn(
        'flex flex-col justify-between',
        embed ? 'gap-y-8' : 'gap-y-24',
      )}
    >
      <div className={cn('flex flex-col', embed ? 'gap-y-8' : 'gap-y-12')}>
        <Form {...form}>
          <form
            onSubmit={submit(onSubmit)}
            className={cn('flex flex-col', embed ? 'gap-y-8' : 'gap-y-12')}
          >
            <div className="flex flex-col gap-y-6">
              <FormField
                control={control}
                name="customer_email"
                rules={{
                  required: t('checkout.form.fieldRequired'),
                }}
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>{t('checkout.form.email')}</FormLabel>
                    <FormControl>
                      <Input
                        type="email"
                        autoComplete="email"
                        {...field}
                        value={field.value || ''}
                        onBlur={(e) => {
                          field.onBlur()
                          if (e.target.validity.valid) {
                            captureContact('customer_email', e.target.value)
                          }
                        }}
                        disabled={checkout.customer_id !== null}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              {children}

              {checkout.is_payment_form_required && !isWalletPayment && (
                <FormField
                  control={control}
                  name="customer_name"
                  rules={{
                    required: t('checkout.form.fieldRequired'),
                  }}
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>{t('checkout.form.cardholderName')}</FormLabel>
                      <FormControl>
                        <Input
                          type="text"
                          autoComplete="name"
                          {...field}
                          value={field.value || ''}
                          onBlur={(e) => {
                            field.onBlur()
                            captureContact('customer_name', e.target.value)
                          }}
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
              )}

              {(checkout.is_payment_form_required ||
                checkout.require_billing_address) && (
                <>
                  <FormItem
                    className={
                      // Hacky CSS which will be removed once the experiment (checkout_us_short_billing_address) is concluded
                      isShortUSBillingAddress
                        ? 'grid grid-cols-2 gap-x-2 [&>*]:col-span-2 [&>.grid]:col-span-1 [&>.grid+*]:col-span-1'
                        : undefined
                    }
                  >
                    <FormLabel>
                      {t('checkout.form.billingAddress.label')}
                    </FormLabel>
                    {isDisplayedField(
                      checkout.billing_address_fields.line1,
                    ) && (
                      <FormControl>
                        <FormField
                          control={control}
                          name="customer_billing_address.line1"
                          rules={{
                            required: isRequiredField(
                              checkout.billing_address_fields.line1,
                            )
                              ? t('checkout.form.fieldRequired')
                              : false,
                          }}
                          render={({ field }) => (
                            <>
                              <Input
                                type="text"
                                autoComplete="billing address-line1"
                                placeholder={t(
                                  'checkout.form.billingAddress.line1',
                                )}
                                {...field}
                                value={field.value || ''}
                                onBlur={() => {
                                  field.onBlur()
                                  void sendBillingAddress()
                                }}
                              />
                              <FormMessage />
                            </>
                          )}
                        />
                      </FormControl>
                    )}
                    {isDisplayedField(
                      checkout.billing_address_fields.line2,
                    ) && (
                      <FormControl>
                        <FormField
                          control={control}
                          name="customer_billing_address.line2"
                          rules={{
                            required: isRequiredField(
                              checkout.billing_address_fields.line2,
                            )
                              ? t('checkout.form.fieldRequired')
                              : false,
                          }}
                          render={({ field }) => (
                            <>
                              <Input
                                type="text"
                                autoComplete="billing address-line2"
                                placeholder={t(
                                  'checkout.form.billingAddress.line2',
                                )}
                                {...field}
                                value={field.value || ''}
                                onBlur={() => {
                                  field.onBlur()
                                  void sendBillingAddress()
                                }}
                              />
                              <FormMessage />
                            </>
                          )}
                        />
                      </FormControl>
                    )}
                    {(isDisplayedField(
                      checkout.billing_address_fields.postal_code,
                    ) ||
                      isDisplayedField(
                        checkout.billing_address_fields.city,
                      )) && (
                      <div
                        className={
                          isDisplayedField(
                            checkout.billing_address_fields.postal_code,
                          ) &&
                          isDisplayedField(checkout.billing_address_fields.city)
                            ? 'grid grid-cols-2 gap-x-2'
                            : 'grid grid-cols-1'
                        }
                      >
                        {isDisplayedField(
                          checkout.billing_address_fields.postal_code,
                        ) && (
                          <FormControl>
                            <FormField
                              control={control}
                              name="customer_billing_address.postal_code"
                              rules={{
                                required: isRequiredField(
                                  checkout.billing_address_fields.postal_code,
                                )
                                  ? t('checkout.form.fieldRequired')
                                  : false,
                              }}
                              render={({ field }) => (
                                <div className="space-y-2">
                                  <Input
                                    type="text"
                                    autoComplete="billing postal-code"
                                    placeholder={t(
                                      'checkout.form.billingAddress.postalCode',
                                    )}
                                    {...field}
                                    value={field.value || ''}
                                    onBlur={() => {
                                      field.onBlur()
                                      void sendBillingAddress()
                                    }}
                                  />
                                  <FormMessage />
                                </div>
                              )}
                            />
                          </FormControl>
                        )}
                        {isDisplayedField(
                          checkout.billing_address_fields.city,
                        ) && (
                          <FormControl>
                            <FormField
                              control={control}
                              name="customer_billing_address.city"
                              rules={{
                                required: isRequiredField(
                                  checkout.billing_address_fields.city,
                                )
                                  ? t('checkout.form.fieldRequired')
                                  : false,
                              }}
                              render={({ field }) => (
                                <div className="space-y-2">
                                  <Input
                                    type="text"
                                    autoComplete="billing address-level2"
                                    placeholder={t(
                                      'checkout.form.billingAddress.city',
                                    )}
                                    {...field}
                                    value={field.value || ''}
                                    onBlur={() => {
                                      field.onBlur()
                                      void sendBillingAddress()
                                    }}
                                  />
                                  <FormMessage />
                                </div>
                              )}
                            />
                          </FormControl>
                        )}
                      </div>
                    )}
                    {isDisplayedField(
                      checkout.billing_address_fields.state,
                    ) && (
                      <FormControl>
                        <FormField
                          control={control}
                          name="customer_billing_address.state"
                          rules={{
                            required: isRequiredField(
                              checkout.billing_address_fields.state,
                            )
                              ? t('checkout.form.fieldRequired')
                              : false,
                          }}
                          render={({ field }) => {
                            const statePicker = (
                              <>
                                <CountryStatePicker
                                  name={field.name}
                                  autoComplete="billing address-level1"
                                  data-testid="billing-state"
                                  country={country}
                                  value={field.value || ''}
                                  onChange={field.onChange}
                                  onBlur={() => {
                                    field.onBlur()
                                    void sendBillingAddress()
                                  }}
                                  placeholder={
                                    usesStateLabel(country)
                                      ? t('checkout.form.billingAddress.state')
                                      : t(
                                          'checkout.form.billingAddress.province',
                                        )
                                  }
                                  fallbackPlaceholder={t(
                                    'checkout.form.billingAddress.stateProvince',
                                  )}
                                />
                                <FormMessage />
                              </>
                            )
                            return isShortUSBillingAddress ? (
                              // Hacky CSS which will be removed once the experiment (checkout_us_short_billing_address) is concluded
                              <div className="flex flex-col gap-2 [&>div]:mb-0">
                                {statePicker}
                              </div>
                            ) : (
                              statePicker
                            )
                          }}
                        />
                      </FormControl>
                    )}
                    {isDisplayedField(
                      checkout.billing_address_fields.country,
                    ) && (
                      <FormControl>
                        <FormField
                          control={control}
                          name="customer_billing_address.country"
                          rules={{
                            required: isRequiredField(
                              checkout.billing_address_fields.country,
                            )
                              ? t('checkout.form.fieldRequired')
                              : false,
                          }}
                          render={({ field }) => (
                            <>
                              <CountryPicker
                                data-testid="billing-country"
                                allowedCountries={
                                  enums.addressInputCountryValues
                                }
                                name={field.name}
                                autoComplete="billing country"
                                value={field.value || undefined}
                                onChange={field.onChange}
                                placeholder={t(
                                  'checkout.form.billingAddress.country',
                                )}
                                locale={locale}
                              />
                              <FormMessage />
                            </>
                          )}
                        />
                      </FormControl>
                    )}
                    {errors.customer_billing_address?.message && (
                      <p className="text-destructive-foreground text-sm">
                        {errors.customer_billing_address.message}
                      </p>
                    )}
                  </FormItem>

                  <FormField
                    control={control}
                    name="is_business_customer"
                    render={({ field }) => (
                      <FormItem className="-mt-4">
                        <div className="flex flex-row items-center space-y-0 space-x-2">
                          <FormControl>
                            <Checkbox
                              className={cn(
                                'dark:border-polar-600 cursor-pointer border-gray-300',
                                field.value ? 'border-primary' : '',
                              )}
                              checked={field.value ? field.value : false}
                              onCheckedChange={(checked) => {
                                field.onChange(checked)
                                updateBusinessCustomer(!!checked)
                              }}
                            />
                          </FormControl>
                          <FormLabel className="dark:text-polar-400 cursor-pointer">
                            {t('checkout.form.purchasingAsBusiness')}
                          </FormLabel>
                        </div>
                        <FormMessage />
                      </FormItem>
                    )}
                  />

                  {isBusinessCustomer && (
                    <div className="dark:border-polar-700 flex flex-col gap-y-4 rounded-2xl border border-gray-200 p-4">
                      <span className="text-sm font-medium">
                        {t('checkout.form.billingDetails')}
                      </span>
                      <FormField
                        control={control}
                        name="customer_billing_name"
                        rules={{
                          required: t('checkout.form.fieldRequired'),
                        }}
                        render={({ field }) => (
                          <FormItem>
                            <FormControl>
                              <Input
                                type="text"
                                autoComplete="billing organization"
                                data-testid="business-name"
                                placeholder={t('checkout.form.businessName')}
                                {...field}
                                value={field.value || ''}
                              />
                            </FormControl>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                      <FormField
                        control={control}
                        name="customer_tax_id"
                        render={({ field }) => (
                          <FormItem>
                            <FormControl>
                              <div className="relative">
                                <Input
                                  type="text"
                                  autoComplete="off"
                                  data-testid="tax-id"
                                  placeholder={`${t('checkout.form.taxId')} (${t('checkout.form.optional')})`}
                                  {...field}
                                  value={field.value || ''}
                                  disabled={validTaxID}
                                />
                                <div className="absolute inset-y-0 inset-e-1 z-10 flex items-center gap-1">
                                  {!validTaxID && taxId && (
                                    <Button
                                      type="button"
                                      variant="secondary"
                                      size="sm"
                                      onClick={addTaxID}
                                    >
                                      {t('checkout.form.apply')}
                                    </Button>
                                  )}
                                  {validTaxID && (
                                    <Button
                                      type="button"
                                      variant="secondary"
                                      size="sm"
                                      onClick={() => clearTaxId()}
                                    >
                                      <XIcon className="h-4 w-4" />
                                    </Button>
                                  )}
                                </div>
                              </div>
                            </FormControl>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                    </div>
                  )}
                </>
              )}
              {checkout.attached_custom_fields &&
                checkout.attached_custom_fields.map(
                  ({ custom_field, required }) => (
                    <FormField
                      key={custom_field.id}
                      control={control}
                      name={`custom_field_data.${custom_field.slug}`}
                      rules={{
                        required: required
                          ? t('checkout.form.fieldRequired')
                          : undefined,
                      }}
                      render={({ field }) => (
                        <CustomFieldInput
                          customField={custom_field}
                          required={required}
                          field={field}
                        />
                      )}
                    />
                  ),
                )}
            </div>
            {beforeSubmit}
            {trialUnavailable && (
              <CheckoutBanner
                title={t('checkout.trialUnavailable.title')}
                description={t('checkout.trialUnavailable.description')}
                className={embed ? '-my-4' : '-my-6'}
              />
            )}
            <div className="flex w-full flex-col items-center justify-center gap-y-2">
              <Button
                type="submit"
                size="lg"
                wrapperClassNames="text-base"
                className="w-full"
                disabled={disabled || isUpdatePending || !isPaymentFormReady}
                loading={loading}
              >
                {checkoutLabel}
              </Button>
              {loading && loadingLabel && (
                <p className="dark:text-polar-500 text-sm text-gray-500">
                  {loadingLabel}
                </p>
              )}
              {disabled && !loading && (
                <p className="text-sm text-red-500 dark:text-red-500">
                  {t('checkout.cta.paymentsUnavailable')}
                </p>
              )}
              {errors.root && (
                <p className="text-destructive-foreground text-sm">
                  {errors.root.message}
                </p>
              )}
            </div>
          </form>
        </Form>
        <div>
          <MandateText
            isPaymentRequired={checkout.is_payment_form_required}
            isTrial={!!checkout.active_trial_interval}
            isRecurring={!!interval}
            hasTemporaryDiscount={isTemporaryDiscount(checkout.discount)}
            buttonLabel={checkoutLabel}
            locale={locale}
          />
        </div>
      </div>
      <a
        href="https://polar.sh?utm_source=checkout"
        className="dark:text-polar-600 flex w-full flex-row items-center justify-center gap-x-3 text-sm text-gray-400"
        target="_blank"
        rel="noreferrer"
      >
        <span>{t('checkout.footer.poweredBy')}</span>
        <PolarLogo className="h-5" />
      </a>
    </div>
  )
}

interface CheckoutFormProps {
  form: UseFormReturn<schemas['CheckoutUpdatePublic']>
  checkout: schemas['CheckoutPublic']
  update: (
    data: schemas['CheckoutUpdatePublic'],
  ) => Promise<schemas['CheckoutPublic']>
  confirm: (
    data: schemas['CheckoutConfirmStripe'],
    stripe: Stripe | null,
    elements: StripeElements | null,
  ) => Promise<schemas['CheckoutPublicConfirmed']>
  loading: boolean
  loadingLabel: string | undefined
  disabled?: boolean
  isUpdatePending?: boolean
  theme?: 'light' | 'dark'
  themePreset: ThemingPresetProps
  locale?: AcceptedLocale
  beforeSubmit?: React.ReactNode
  embed?: boolean
  webMCP?: boolean
  loadStripe?: (publishableKey: string) => Promise<Stripe | null>
}

const StripeCheckoutForm = (props: CheckoutFormProps) => {
  const {
    form,
    checkout,
    confirm,
    update,
    themePreset: themePresetProps,
    locale,
    loadStripe: loadStripeOverride,
  } = props
  const {
    payment_processor_metadata: { publishable_key },
  } = checkout
  const stripePromise = useMemo(
    () =>
      loadStripeOverride
        ? loadStripeOverride(publishable_key)
        : loadStripe(publishable_key, {
            developerTools: { assistant: { enabled: false } },
          }),
    [publishable_key, loadStripeOverride],
  )

  const [selectedPaymentMethod, setSelectedPaymentMethod] = useState<
    string | undefined
  >()
  const isWalletPayment = selectedPaymentMethod
    ? WALLET_PAYMENT_METHODS.includes(selectedPaymentMethod)
    : false
  const t = useTranslations(locale ?? 'en')
  const [isPaymentElementReady, setIsPaymentElementReady] = useState(false)
  const [isPaymentElementComplete, setIsPaymentElementComplete] =
    useState(false)
  if (!checkout.is_payment_form_required && isPaymentElementReady) {
    setIsPaymentElementReady(false)
  }
  const isPaymentFormReady =
    !checkout.is_payment_form_required || isPaymentElementReady

  const onPaymentElementReady = useCallback(() => {
    setIsPaymentElementReady(true)
  }, [])

  const onPaymentElementLoadError = useCallback(() => {
    form.setError('root', {
      message: t('checkout.loading.paymentFormNotLoaded'),
    })
  }, [form, t])

  useEffect(() => {
    if (!checkout.is_payment_form_required) return
    stripePromise.then((stripe) => {
      if (!stripe) {
        onPaymentElementLoadError()
      }
    }, onPaymentElementLoadError)
  }, [
    stripePromise,
    checkout.is_payment_form_required,
    onPaymentElementLoadError,
  ])

  const onPaymentElementChange = useCallback(
    async (event: StripePaymentElementChangeEvent) => {
      setSelectedPaymentMethod(event.value.type)
      setIsPaymentElementComplete(event.value.type === 'card' && event.complete)
      if (event.value.type !== checkout.payment_method_type) {
        try {
          await update({ payment_method_type: event.value.type })
        } catch {
          /* API errors handled by provider */
        }
      }
    },
    [checkout.payment_method_type, update],
  )

  const elementsOptions = useMemo<StripeElementsOptionsMode>(() => {
    if (
      checkout.is_payment_setup_required &&
      checkout.is_payment_required &&
      checkout.total_amount
    ) {
      return {
        mode: 'subscription',
        setupFutureUsage: 'off_session',
        paymentMethodCreation: 'manual',
        amount: checkout.total_amount,
        currency: checkout.currency,
      }
    } else if (checkout.is_payment_required && checkout.total_amount) {
      return {
        mode: 'payment',
        paymentMethodCreation: 'manual',
        amount: checkout.total_amount,
        currency: checkout.currency,
      }
    }

    return {
      mode: 'setup',
      paymentMethodCreation: 'manual',
      setupFutureUsage: 'off_session',
      currency: checkout.currency,
    }
  }, [checkout])

  return (
    <Elements
      stripe={stripePromise}
      options={{
        ...elementsOptions,
        allowedPaymentMethodTypes: checkout.payment_method_types,
        locale: locale ? convertLocaleToStripeElementLocale(locale) : undefined,
        customerSessionClientSecret: (
          checkout.payment_processor_metadata as {
            customer_session_client_secret?: string
          }
        ).customer_session_client_secret,
        appearance: themePresetProps.stripe,
      }}
    >
      <ElementsConsumer>
        {({
          stripe,
          elements,
        }: {
          elements: StripeElements | null
          stripe: Stripe | null
        }) => (
          <BaseCheckoutForm
            {...props}
            checkout={checkout}
            confirm={(data) => confirm(data, stripe, elements)}
            isWalletPayment={isWalletPayment}
            isPaymentFormReady={isPaymentFormReady}
            isPaymentFormComplete={isPaymentElementComplete}
            focusPaymentForm={({ clear }) => {
              const paymentElement = elements?.getElement('payment')
              if (!paymentElement) {
                return false
              }
              if (clear) {
                paymentElement.clear()
              }
              paymentElement.focus()
              return true
            }}
          >
            {checkout.is_payment_form_required && (
              <PaymentElement
                options={{
                  paymentMethodOrder:
                    checkout.currency === 'krw'
                      ? KRW_PAYMENT_METHOD_ORDER
                      : DEFAULT_PAYMENT_METHOD_ORDER,
                  layout: 'tabs',
                  fields: {
                    billingDetails: {
                      name: 'never',
                      email: 'never',
                      phone: 'never',
                      address: 'never',
                    },
                  },
                  terms: {
                    applePay: 'never',
                    auBecsDebit: 'never',
                    bancontact: 'never',
                    card: 'never',
                    cashapp: 'never',
                    googlePay: 'never',
                    ideal: 'never',
                    paypal: 'never',
                    sepaDebit: 'never',
                    sofort: 'never',
                    usBankAccount: 'never',
                  },
                }}
                onChange={onPaymentElementChange}
                onReady={onPaymentElementReady}
                onLoadError={onPaymentElementLoadError}
              />
            )}
          </BaseCheckoutForm>
        )}
      </ElementsConsumer>
    </Elements>
  )
}

const DummyCheckoutForm = (props: CheckoutFormProps) => {
  const { checkout, disabled } = props
  return (
    <BaseCheckoutForm
      {...props}
      confirm={async () => ({
        ...checkout,
        status: 'confirmed',
        customer_session_token: '',
      })}
      update={async () => checkout}
      disabled={disabled ?? true}
    />
  )
}

const CheckoutForm = (props: CheckoutFormProps) => {
  const {
    checkout: { payment_processor },
  } = props

  if (payment_processor === 'stripe') {
    return <StripeCheckoutForm {...props} />
  }
  return <DummyCheckoutForm {...props} />
}

export default CheckoutForm
