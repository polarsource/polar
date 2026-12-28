import { type schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { PaymentElement } from '@stripe/react-stripe-js'
import { PortalSection } from '../PortalPrimitives'
import { SavedCardsSelector } from '../SavedCardsSelector'
import { OrderPaymentCard } from './OrderPaymentCard'

export const PaymentMethodCard = ({
  savedPaymentMethods,
  selectedSavedPaymentMethodId,
  useNewPaymentMethod,
  onUseNewPaymentMethodChange,
  onSelectSavedPaymentMethod,
  onNewPaymentMethodChange,
  disabled,
}: {
  savedPaymentMethods: schemas['CustomerPaymentMethod'][]
  selectedSavedPaymentMethodId: string | null
  useNewPaymentMethod: boolean
  onUseNewPaymentMethodChange: (useNewPaymentMethod: boolean) => void
  onSelectSavedPaymentMethod: (paymentMethodId: string) => void
  onNewPaymentMethodChange: () => void
  disabled?: boolean
}) => (
  <OrderPaymentCard>
    <PortalSection
      title="Payment method"
      actions={
        !useNewPaymentMethod ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onUseNewPaymentMethodChange(true)}
            disabled={disabled}
          >
            Use a different method
          </Button>
        ) : savedPaymentMethods.length > 0 ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onUseNewPaymentMethodChange(false)}
            disabled={disabled}
          >
            Use a saved method
          </Button>
        ) : null
      }
    >
      {useNewPaymentMethod ? (
        <PaymentElement
          onChange={onNewPaymentMethodChange}
          options={{
            layout: 'tabs',
            fields: {
              billingDetails: {
                name: 'never',
                email: 'never',
                phone: 'never',
                address: 'never',
              },
            },
          }}
        />
      ) : (
        <SavedCardsSelector
          paymentMethods={savedPaymentMethods}
          selectedPaymentMethodId={selectedSavedPaymentMethodId}
          onSelectPaymentMethod={onSelectSavedPaymentMethod}
          onAddNewCard={() => onUseNewPaymentMethodChange(true)}
          disabled={disabled}
          showAddNewCard={false}
        />
      )}
    </PortalSection>
  </OrderPaymentCard>
)
