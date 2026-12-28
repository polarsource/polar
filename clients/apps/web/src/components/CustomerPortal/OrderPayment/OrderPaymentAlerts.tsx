import { Alert } from '@polar-sh/orbit'

export const ConfirmingPaymentAlert = () => (
  <Alert
    variant="info"
    surface="primary"
    loading
    title="Confirming your payment…"
    description="This can take a few moments. Keep this page open."
  />
)

export const UnconfirmedPaymentAlert = () => (
  <Alert
    variant="warning"
    surface="primary"
    title="Your payment is still processing"
    description="We'll update your order once it's confirmed. Check back in a few minutes."
  />
)
