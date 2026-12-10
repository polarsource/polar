'use client'

import CheckoutHeroPrice from '@/checkout/components/CheckoutHeroPrice'
import { useProductCheckoutForm } from '@/checkout/providers/CheckoutFormProvider'
import { useTranslations } from '@polar-sh/i18n'
import { cn } from '@polar-sh/ui/lib/utils'
import { ChevronDown } from '@polar-sh/orbit/icons'
import { useId, useState } from 'react'
import { CheckoutOrderSummary } from './CheckoutOrderSummary'

export const CheckoutCollapsibleOrderSummary = () => {
  const { checkout, locale } = useProductCheckoutForm()
  const t = useTranslations(locale)
  const [expanded, setExpanded] = useState(false)
  const summaryId = useId()

  return (
    <div className="flex flex-col gap-y-8 md:sticky md:top-8">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={summaryId}
        onClick={() => setExpanded((value) => !value)}
        className="dark:border-polar-700 dark:bg-polar-950 -mx-4 flex cursor-pointer flex-row items-center justify-between gap-x-4 border-y border-gray-200 bg-gray-50 px-4 py-4 text-start min-[480px]:mx-0 min-[480px]:rounded-2xl min-[480px]:border-x md:hidden"
      >
        <span className="flex flex-row items-center gap-x-1 font-medium">
          {t('checkout.orderSummary')}
          <ChevronDown
            size={16}
            className={cn(
              'translate-y-px transition-transform',
              expanded && 'rotate-180',
            )}
          />
        </span>
        <span className="shrink-0 text-end font-medium">
          <CheckoutHeroPrice checkout={checkout} locale={locale} compact />
        </span>
      </button>
      <div
        id={summaryId}
        className={cn('flex-col gap-y-8', expanded ? 'flex' : 'hidden md:flex')}
      >
        <CheckoutOrderSummary />
      </div>
    </div>
  )
}
