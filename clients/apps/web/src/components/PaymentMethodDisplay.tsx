import type { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Wallet } from '@polar-sh/orbit/icons'
import CreditCardBrandIcon from './CreditCardBrandIcon'
import WalletBrandIcon, { hasWalletBrandIcon } from './WalletBrandIcon'

export interface PaymentMethodCardInfo {
  brand: string | null
  last4: string | null
  exp_month?: number
  exp_year?: number
  wallet?: string | null
}

type CardLikeMetadata = Partial<
  schemas['PaymentMethodCardMetadata'] & schemas['PaymentMethodKrCardMetadata']
>

export const getPaymentMethodCardInfo = (paymentMethod: {
  type: string
  method_metadata?: unknown
}): PaymentMethodCardInfo | null => {
  if (paymentMethod.type !== 'card' && paymentMethod.type !== 'kr_card') {
    return null
  }
  const metadata = (paymentMethod.method_metadata ?? {}) as CardLikeMetadata
  const brand = metadata.brand ?? null
  const last4 = metadata.last4 ?? null
  if (!brand && !last4) {
    return null
  }
  return {
    brand,
    last4,
    exp_month: metadata.exp_month,
    exp_year: metadata.exp_year,
    wallet: metadata.wallet,
  }
}

interface PaymentMethodDisplayProps {
  type: string
  card?: PaymentMethodCardInfo | null
}

const PAYMENT_METHOD_TYPE_LABELS: Record<string, string> = {
  link: 'Link',
  paypal: 'PayPal',
  amazon_pay: 'Amazon Pay',
  kr_card: 'Korean card',
  kakao_pay: 'Kakao Pay',
  naver_pay: 'Naver Pay',
  samsung_pay: 'Samsung Pay',
  payco: 'PAYCO',
  sepa_debit: 'SEPA Debit',
  us_bank_account: 'ACH Debit',
  bacs_debit: 'Bacs Debit',
}

const capitalize = (value: string): string =>
  value.length === 0 ? value : `${value[0].toUpperCase()}${value.slice(1)}`

export const getPaymentMethodTypeLabel = (type: string): string =>
  PAYMENT_METHOD_TYPE_LABELS[type] ?? capitalize(type.split('_').join(' '))

export const PaymentMethodDisplay = ({
  type,
  card,
}: PaymentMethodDisplayProps) => {
  if (card) {
    const label = card.brand
      ? capitalize(card.brand)
      : getPaymentMethodTypeLabel(type)
    const walletLabel =
      card.wallet && !hasWalletBrandIcon(card.wallet)
        ? ` · ${getPaymentMethodTypeLabel(card.wallet)}`
        : ''
    return (
      <Box alignItems="center" columnGap="m" flexGrow={1}>
        <Box alignItems="center" columnGap="xs">
          {card.wallet && (
            <WalletBrandIcon wallet={card.wallet} height="2.333em" />
          )}
          <CreditCardBrandIcon
            width="3.5em"
            brand={card.brand ?? 'unknown'}
            className="dark:border-polar-700 rounded-lg border border-gray-200"
          />
        </Box>
        <Box flexDirection="column">
          <Text>{`${label}${card.last4 ? ` •••• ${card.last4}` : ''}${walletLabel}`}</Text>
          {card.exp_month !== undefined && card.exp_year !== undefined && (
            <Text color="text-secondary" fontSize={1} lineHeight="snug">
              Expires {card.exp_month}/{card.exp_year}
            </Text>
          )}
        </Box>
      </Box>
    )
  }

  return (
    <Box alignItems="center" columnGap="m" flexGrow={1}>
      <Box
        alignItems="center"
        justifyContent="center"
        width="3.5em"
        aspectRatio="3 / 2"
        borderRadius="m"
        borderWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Wallet className="h-5 w-5" />
      </Box>
      <Text>{getPaymentMethodTypeLabel(type)}</Text>
    </Box>
  )
}
