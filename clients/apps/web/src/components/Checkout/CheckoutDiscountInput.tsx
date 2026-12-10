'use client'

import { useWatch } from 'react-hook-form'
import { useCheckoutForm } from '@/checkout/providers/CheckoutFormProvider'
import type { schemas } from '@polar-sh/client'
import {
  DEFAULT_LOCALE,
  useTranslations,
  type AcceptedLocale,
} from '@polar-sh/i18n'
import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useCallback, useId, useState } from 'react'

const XIcon = ({ className }: { className?: string }) => {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </svg>
  )
}

interface CheckoutDiscountInputProps {
  checkout: schemas['CheckoutPublic']
  update: (
    data: schemas['CheckoutUpdatePublic'],
  ) => Promise<schemas['CheckoutPublic']>
  locale?: AcceptedLocale
  collapsible?: boolean
}

export const CheckoutDiscountInput = ({
  checkout,
  update,
  locale = DEFAULT_LOCALE,
  collapsible = false,
}: CheckoutDiscountInputProps) => {
  const t = useTranslations(locale)
  const [expanded, setExpanded] = useState(false)
  const discountCodeInputId = useId()
  const { form } = useCheckoutForm()
  const { control, setValue, clearErrors } = form

  const hasDiscount = !!checkout.discount

  const discountCode = useWatch({ control, name: 'discount_code' })

  const addDiscountCode = useCallback(async () => {
    if (!discountCode) return
    clearErrors('discount_code')
    try {
      await update({ discount_code: discountCode })
    } catch {
      // Error already handled by update() via setValidationErrors
    }
  }, [update, discountCode, clearErrors])

  const removeDiscountCode = useCallback(async () => {
    clearErrors('discount_code')
    setValue('discount_code', null)
    try {
      await update({ discount_code: null })
    } catch {
      // Error already handled by update()
    }
    setExpanded(false)
  }, [update, clearErrors, setValue])

  if (!checkout.allow_discount_codes || !checkout.is_discount_applicable) {
    return null
  }

  if (collapsible && !hasDiscount && !expanded) {
    return (
      <div className="flex justify-end">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => setExpanded(true)}
        >
          {t('checkout.form.addDiscountCode')}
        </Button>
      </div>
    )
  }

  return (
    <Form {...form}>
      <div className="flex flex-col gap-1">
        {!collapsible && (
          <label
            htmlFor={discountCodeInputId}
            className="flex flex-row items-center justify-between text-sm"
          >
            <span>{t('checkout.form.discountCode')}</span>
            <span className="dark:text-polar-500 text-xs text-gray-500">
              {t('checkout.form.optional')}
            </span>
          </label>
        )}
        <FormField
          control={control}
          name="discount_code"
          render={({ field }) => (
            <FormItem>
              <FormControl>
                <div className="relative">
                  <Input
                    id={discountCodeInputId}
                    type="text"
                    autoComplete="off"
                    placeholder={
                      collapsible ? t('checkout.form.discountCode') : undefined
                    }
                    {...field}
                    value={field.value || ''}
                    disabled={hasDiscount}
                    onKeyDown={(e) => {
                      if (e.key !== 'Enter') return
                      e.preventDefault()
                      addDiscountCode()
                    }}
                  />
                  <div className="absolute inset-y-0 inset-e-1 z-10 flex items-center">
                    {!hasDiscount && discountCode && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={addDiscountCode}
                        className={collapsible ? 'h-6 px-2 text-xs' : undefined}
                      >
                        {t('checkout.form.apply')}
                      </Button>
                    )}
                    {hasDiscount && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={removeDiscountCode}
                        className={collapsible ? 'h-6 w-6 px-0' : undefined}
                      >
                        <XIcon
                          className={collapsible ? 'h-3 w-3' : 'h-4 w-4'}
                        />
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
    </Form>
  )
}
