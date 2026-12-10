'use client'

import Checkout from '@/components/Checkout/Checkout'
import CheckoutLayout from '@/components/Checkout/CheckoutLayout'
import { useCheckoutForm } from '@/checkout/providers/CheckoutFormProvider'
import { getLocaleDirection } from '@polar-sh/i18n'

const ClientPage = ({
  embed,
  theme,
}: {
  embed: boolean
  theme?: 'light' | 'dark'
}) => {
  const { checkout, locale } = useCheckoutForm()

  return (
    <CheckoutLayout
      checkout={checkout}
      embed={embed}
      theme={theme}
      dir={getLocaleDirection(locale)}
    >
      <Checkout embed={embed} theme={theme} />
    </CheckoutLayout>
  )
}

export default ClientPage
