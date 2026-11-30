import { type schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { PaymentElement } from '@stripe/react-stripe-js'
import { PortalSection } from '../PortalPrimitives'
import { SavedCardsSelector } from '../SavedCardsSelector'
import { OrderPaymentCard } from './OrderPaymentCard'

export type SavedCard =
  | schemas['PaymentMethodCard']
  | schemas['PaymentMethodKrCard']

export const PaymentMethodCard = ({
  savedCards,
  selectedSavedCardId,
  useNewCard,
  onUseNewCardChange,
  onSelectSavedCard,
  onNewCardChange,
  disabled,
}: {
  savedCards: SavedCard[]
  selectedSavedCardId: string | null
  useNewCard: boolean
  onUseNewCardChange: (useNewCard: boolean) => void
  onSelectSavedCard: (paymentMethodId: string) => void
  onNewCardChange: () => void
  disabled?: boolean
}) => (
  <OrderPaymentCard>
    <PortalSection
      title="Payment method"
      actions={
        !useNewCard ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onUseNewCardChange(true)}
            disabled={disabled}
          >
            Use a different card
          </Button>
        ) : savedCards.length > 0 ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onUseNewCardChange(false)}
            disabled={disabled}
          >
            Use a saved card
          </Button>
        ) : null
      }
    >
      {useNewCard ? (
        <PaymentElement
          onChange={onNewCardChange}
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
          paymentMethods={savedCards}
          selectedPaymentMethodId={selectedSavedCardId}
          onSelectPaymentMethod={onSelectSavedCard}
          onAddNewCard={() => onUseNewCardChange(true)}
          disabled={disabled}
          showAddNewCard={false}
        />
      )}
    </PortalSection>
  </OrderPaymentCard>
)
