import { isCardPayment, isKrCardPayment } from '@/utils/payment'
import { schemas } from '@polar-sh/client'
import { PaymentMethodDisplay } from '../PaymentMethodDisplay'

const PaymentMethod = ({ payment }: { payment: schemas['Payment'] }) => {
  const metadata =
    isCardPayment(payment) || isKrCardPayment(payment)
      ? payment.method_metadata
      : null

  if (metadata?.last4) {
    return (
      <PaymentMethodDisplay
        type={payment.method}
        compact
        card={{
          brand: metadata.brand,
          last4: metadata.last4,
          wallet: isCardPayment(payment)
            ? payment.method_metadata.wallet
            : null,
        }}
      />
    )
  }

  return <PaymentMethodDisplay type={payment.method} compact />
}

export default PaymentMethod
