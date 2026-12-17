'use client'

import { isReactivationOrder } from '@/utils/order'
import { MandateText } from '@polar-sh/checkout/components'
import { type Client, type schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Alert, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Form } from '@polar-sh/ui/components/ui/form'
import { useElements, useStripe } from '@stripe/react-stripe-js'
import { useEffect, useState } from 'react'
import { useForm, useFormState } from 'react-hook-form'
import {
  type CustomerPortalCustomerUpdate,
  getBillingDetailsValues,
  hasCompleteBillingAddress,
} from '../BillingDetailsFields'
import { BillingDetailsCard } from './BillingDetailsCard'
import { PaymentMethodCard } from './PaymentMethodCard'
import { useOrderPayment } from './useOrderPayment'

export const OrderPaymentForm = ({
  api,
  order,
  customer,
  savedPaymentMethods,
  onOrderUpdated,
  onSucceeded,
}: {
  api: Client
  order: schemas['CustomerOrder']
  customer: schemas['CustomerPortalCustomer']
  savedPaymentMethods: schemas['CustomerPaymentMethod'][]
  onOrderUpdated: (order: schemas['CustomerOrder']) => void
  onSucceeded: () => void
}) => {
  const stripe = useStripe()
  const elements = useElements()
  const { state, pay, resume, clearError } = useOrderPayment({
    api,
    orderId: order.id,
    onSucceeded,
  })
  useEffect(() => {
    if (stripe) {
      resume(stripe)
    }
  }, [stripe, resume])

  const [selectedPaymentMethodId, setSelectedPaymentMethodId] = useState<
    string | null
  >(customer.default_payment_method_id ?? null)
  const [prefersNewPaymentMethod, setPrefersNewPaymentMethod] = useState(false)
  // A billing change can narrow the order's payment method types
  const savedPaymentMethodId =
    savedPaymentMethods.find(({ id }) => id === selectedPaymentMethodId)?.id ??
    null
  const useNewPaymentMethod =
    prefersNewPaymentMethod || savedPaymentMethods.length === 0
  const [editingBilling, setEditingBilling] = useState(
    () => !hasCompleteBillingAddress(order.billing_address),
  )

  const form = useForm<CustomerPortalCustomerUpdate>({
    defaultValues: getBillingDetailsValues({ ...order, name: customer.name }),
  })
  const { isDirty } = useFormState({ control: form.control })

  const needsPaymentMethod =
    order.is_payment_required || order.is_payment_setup_required
  const hasPaymentMethod =
    !needsPaymentMethod ||
    (useNewPaymentMethod ? !!elements : !!savedPaymentMethodId)
  const billingReady =
    hasCompleteBillingAddress(order.billing_address) && !isDirty
  const isBusy =
    state.status === 'paying' ||
    state.status === 'confirming' ||
    state.status === 'succeeded'

  const onPay = () =>
    pay(
      stripe,
      !needsPaymentMethod
        ? null
        : useNewPaymentMethod && elements
          ? { elements }
          : { paymentMethodId: savedPaymentMethodId as string },
    )

  const formattedDueAmount = formatCurrency('compact')(
    order.due_amount,
    order.currency,
  )
  const submitLabel = !isReactivationOrder(order)
    ? `Pay ${formattedDueAmount}`
    : order.is_payment_required
      ? `Pay ${formattedDueAmount} and subscribe`
      : 'Reactivate subscription'

  return (
    <Form {...form}>
      <Box flexDirection="column" rowGap="xl">
        <BillingDetailsCard
          api={api}
          order={order}
          customer={customer}
          editing={editingBilling}
          onEditingChange={setEditingBilling}
          onOrderUpdated={onOrderUpdated}
          disabled={isBusy}
        />
        {needsPaymentMethod && (
          <PaymentMethodCard
            savedPaymentMethods={savedPaymentMethods}
            selectedSavedPaymentMethodId={savedPaymentMethodId}
            useNewPaymentMethod={useNewPaymentMethod}
            onUseNewPaymentMethodChange={(value) => {
              clearError()
              setPrefersNewPaymentMethod(value)
            }}
            onSelectSavedPaymentMethod={(paymentMethodId) => {
              clearError()
              setSelectedPaymentMethodId(paymentMethodId)
            }}
            onNewPaymentMethodChange={clearError}
            disabled={isBusy}
          />
        )}
        {state.status === 'failed' && (
          <Alert
            variant="danger"
            surface="primary"
            title="Payment failed"
            description={state.error}
          />
        )}
        {state.status === 'confirming' && (
          <Alert
            variant="info"
            surface="primary"
            loading
            title="Confirming your payment…"
            description="This can take a few moments. Keep this page open."
          />
        )}
        <Button
          size="lg"
          fullWidth
          onClick={onPay}
          loading={isBusy}
          disabled={!billingReady || !hasPaymentMethod}
        >
          {submitLabel}
        </Button>
        <MandateText
          isPaymentRequired={order.is_payment_required}
          isTrial={false}
          isRecurring={order.subscription !== null}
          buttonLabel={submitLabel}
        />
      </Box>
    </Form>
  )
}
