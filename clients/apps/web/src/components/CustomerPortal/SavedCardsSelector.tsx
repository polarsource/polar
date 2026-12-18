'use client'

import type { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { type KeyboardEvent, useState } from 'react'
import CreditCardBrandIcon from '../CreditCardBrandIcon'
import {
  getPaymentMethodCardInfo,
  getPaymentMethodTypeLabel,
} from '../PaymentMethodDisplay'
import { PortalText } from './PortalPrimitives'

interface SavedCardsSelectorProps {
  paymentMethods: schemas['CustomerPaymentMethod'][]
  onSelectPaymentMethod: (paymentMethodId: string) => void
  onAddNewCard: () => void
  disabled?: boolean
  showAddNewCard?: boolean
  selectedPaymentMethodId?: string | null
}

const SelectedBadge = () => (
  <Box
    as="span"
    display="inline-flex"
    alignItems="center"
    columnGap="xs"
    paddingHorizontal="s"
    paddingVertical="xs"
    borderRadius="full"
    backgroundColor="background-primary"
    flexShrink={0}
  >
    <Check size={12} />
    <Text variant="caption">Selected</Text>
  </Box>
)

const SavedPaymentMethodOption = ({
  paymentMethod,
  selected,
  disabled,
  onSelect,
}: {
  paymentMethod: schemas['CustomerPaymentMethod']
  selected: boolean
  disabled: boolean
  onSelect: () => void
}) => {
  const card = getPaymentMethodCardInfo(paymentMethod)
  const label = card?.brand
    ? card.brand.charAt(0).toUpperCase() + card.brand.slice(1)
    : getPaymentMethodTypeLabel(paymentMethod.type)
  const expiry =
    card?.exp_month !== undefined && card?.exp_year !== undefined
      ? `${card.exp_month.toString().padStart(2, '0')}/${card.exp_year}`
      : null

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect()
    }
  }

  return (
    <Box
      role="radio"
      aria-checked={selected}
      aria-disabled={disabled || undefined}
      tabIndex={disabled ? -1 : 0}
      onClick={disabled ? undefined : onSelect}
      onKeyDown={disabled ? undefined : onKeyDown}
      alignItems="center"
      justifyContent="between"
      columnGap="l"
      padding="m"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor={
        selected
          ? 'background-card'
          : { base: 'background-primary', hover: 'background-secondary' }
      }
      cursor={disabled ? undefined : 'pointer'}
      transitionProperty="colors"
      transitionDuration="fast"
      // oxlint-disable-next-line polar/no-classname-box
      className="ring-offset-background focus-visible:ring-ring focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none"
    >
      <Box alignItems="center" columnGap="m" minWidth={0}>
        <CreditCardBrandIcon
          width="2.5em"
          brand={card?.brand ?? 'unknown'}
          className="shrink-0 rounded-sm"
        />
        <Text wrap="nowrap">
          {`${label}${card?.last4 ? ` •••• ${card.last4}` : ''}`}
        </Text>
      </Box>
      {selected ? (
        <SelectedBadge />
      ) : expiry ? (
        <Text color="muted" wrap="nowrap">
          {`Expires ${expiry}`}
        </Text>
      ) : null}
    </Box>
  )
}

export const SavedCardsSelector = ({
  paymentMethods,
  onSelectPaymentMethod,
  onAddNewCard,
  disabled = false,
  showAddNewCard = true,
  selectedPaymentMethodId,
}: SavedCardsSelectorProps) => {
  const [internalSelectedId, setInternalSelectedId] = useState<string | null>(
    null,
  )
  const selectedMethodId =
    selectedPaymentMethodId !== undefined
      ? selectedPaymentMethodId
      : internalSelectedId

  const handleCardSelect = (paymentMethodId: string) => {
    setInternalSelectedId(paymentMethodId)
    onSelectPaymentMethod(paymentMethodId)
  }

  const handleAddNewCard = () => {
    setInternalSelectedId(null)
    onAddNewCard()
  }

  if (paymentMethods.length === 0) {
    return (
      <Box flexDirection="column" rowGap="l">
        <PortalText tone="secondary" className="text-sm">
          No saved payment methods found.
        </PortalText>
        <Box justifyContent="end">
          <Button onClick={handleAddNewCard} disabled={disabled}>
            Add new card
          </Button>
        </Box>
      </Box>
    )
  }

  return (
    <Box flexDirection="column" rowGap="l">
      <PortalText tone="secondary" className="text-sm">
        Choose a saved payment method
      </PortalText>
      <Box
        role="radiogroup"
        aria-label="Saved payment methods"
        flexDirection="column"
        rowGap="s"
      >
        {paymentMethods.map((paymentMethod) => (
          <SavedPaymentMethodOption
            key={paymentMethod.id}
            paymentMethod={paymentMethod}
            selected={selectedMethodId === paymentMethod.id}
            disabled={disabled}
            onSelect={() => handleCardSelect(paymentMethod.id)}
          />
        ))}
      </Box>
      {showAddNewCard && (
        <Box justifyContent="end">
          <Button
            onClick={handleAddNewCard}
            disabled={disabled}
            variant="secondary"
          >
            Use a different method
          </Button>
        </Box>
      )}
    </Box>
  )
}
