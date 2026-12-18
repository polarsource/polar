import { SVGProps } from 'react'
import amex from './amex'
import cartesBancaires from './cartes_bancaires'
import diners from './diners'
import discover from './discover'
import eftposAu from './eftpos_au'
import hipercard from './hipercard'
import interac from './interac'
import jcb from './jcb'
import mastercard from './mastercard'
import unionpay from './unionpay'
import unknown from './unknown'
import visa from './visa'

const getCardIcon = (brand: string) => {
  switch (brand) {
    case 'amex':
      return amex
    case 'cartes_bancaires':
      return cartesBancaires
    case 'diners':
      return diners
    case 'discover':
      return discover
    case 'eftpos_au':
      return eftposAu
    case 'hipercard':
      return hipercard
    case 'interac':
      return interac
    case 'jcb':
      return jcb
    case 'mastercard':
      return mastercard
    case 'unionpay':
      return unionpay
    case 'visa':
      return visa
    default:
      return unknown
  }
}

export const hasCreditCardBrandIcon = (brand: string) =>
  getCardIcon(brand) !== unknown

const CreditCardBrandIcon = ({
  brand,
  ...props
}: SVGProps<SVGSVGElement> & { brand: string }) => {
  const Icon = getCardIcon(brand)
  return (
    <svg viewBox="0 0 24 16" {...props}>
      {Icon}
    </svg>
  )
}

export default CreditCardBrandIcon
