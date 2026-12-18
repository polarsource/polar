import type { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CreditCard, Wallet } from '@polar-sh/orbit/icons'
import CreditCardBrandIcon, {
  hasCreditCardBrandIcon,
} from './CreditCardBrandIcon'
import {
  PaymentMethodBrandTile,
  PaymentMethodFallbackTile,
  getPaymentMethodBrand,
} from './PaymentMethodBrandIcon'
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
  cashapp: 'Cash App',
  alipay: 'Alipay',
  wechat_pay: 'WeChat Pay',
  upi: 'UPI',
  bancontact: 'Bancontact',
  eps: 'EPS',
  ideal: 'iDEAL | Wero',
  kr_card: 'Korean card',
  kakao_pay: 'Kakao Pay',
  naver_pay: 'Naver Pay',
  samsung_pay: 'Samsung Pay',
  apple_pay: 'Apple Pay',
  google_pay: 'Google Pay',
  amex_express_checkout: 'Amex Express Checkout',
  masterpass: 'Masterpass',
  visa_checkout: 'Visa Checkout',
  payco: 'PAYCO',
  sepa_debit: 'SEPA Debit',
  us_bank_account: 'ACH Debit',
  bacs_debit: 'Bacs Debit',
}

const CARD_BRAND_LABELS: Record<string, string> = {
  cartes_bancaires: 'Cartes Bancaires',
  diners: 'Diners Club',
  jcb: 'JCB',
  unionpay: 'UnionPay',
  eftpos_au: 'eftpos',
  interac: 'Interac',
}

const capitalize = (value: string): string =>
  value.length === 0 ? value : `${value[0].toUpperCase()}${value.slice(1)}`

export const getPaymentMethodTypeLabel = (type: string): string =>
  PAYMENT_METHOD_TYPE_LABELS[type] ?? capitalize(type.split('_').join(' '))

const MaskDots = () => (
  <svg
    viewBox="0 0 38.4 6"
    width="1.6em"
    height="0.25em"
    fill="currentColor"
    opacity={0.7}
    aria-hidden
    style={{
      display: 'inline-block',
      verticalAlign: 'middle',
      position: 'relative',
      top: '-0.1em',
      marginInline: '0.4em',
    }}
  >
    {[3, 13.8, 24.6, 35.4].map((cx) => (
      <circle key={cx} cx={cx} cy={3} r={3} />
    ))}
  </svg>
)

export const PaymentMethodDisplay = ({
  type,
  card,
}: PaymentMethodDisplayProps) => {
  if (card) {
    const label = card.brand
      ? (CARD_BRAND_LABELS[card.brand] ?? capitalize(card.brand))
      : getPaymentMethodTypeLabel(type)
    const walletBrand = card.wallet
      ? getPaymentMethodBrand(card.wallet)
      : undefined
    const walletLabel = card.wallet
      ? ` via ${getPaymentMethodTypeLabel(card.wallet)}`
      : ''
    return (
      <Box alignItems="center" columnGap="m" flexGrow={1} minWidth={0}>
        <Box position="relative" flexShrink={0}>
          {hasCreditCardBrandIcon(card.brand ?? 'unknown') ? (
            <CreditCardBrandIcon
              width="3.5em"
              brand={card.brand ?? 'unknown'}
              className="rounded-sm"
            />
          ) : (
            <Box color="text-secondary">
              <PaymentMethodFallbackTile icon={CreditCard} />
            </Box>
          )}
          {card.wallet && (hasWalletBrandIcon(card.wallet) || walletBrand) && (
            <Box position="absolute" right="-0.25em" bottom="-0.25em">
              {hasWalletBrandIcon(card.wallet) ? (
                <WalletBrandIcon wallet={card.wallet} height="1.47em" />
              ) : (
                walletBrand && (
                  <PaymentMethodBrandTile brand={walletBrand} small />
                )
              )}
            </Box>
          )}
        </Box>
        <Box flexDirection="column" minWidth={0}>
          <Text tabularNums truncate>
            {label}
            {card.last4 && (
              <>
                <MaskDots />
                {card.last4}
              </>
            )}
            {walletLabel}
          </Text>
          {card.exp_month !== undefined && card.exp_year !== undefined && (
            <Text color="muted" variant="caption" tabularNums>
              Expires {String(card.exp_month).padStart(2, '0')}/
              {String(card.exp_year % 100).padStart(2, '0')}
            </Text>
          )}
        </Box>
      </Box>
    )
  }

  const brand = getPaymentMethodBrand(type)

  return (
    <Box alignItems="center" columnGap="m" flexGrow={1} minWidth={0}>
      {brand ? (
        <PaymentMethodBrandTile brand={brand} />
      ) : (
        <Box color="text-secondary">
          <PaymentMethodFallbackTile icon={Wallet} />
        </Box>
      )}
      <Text truncate>{getPaymentMethodTypeLabel(type)}</Text>
    </Box>
  )
}
