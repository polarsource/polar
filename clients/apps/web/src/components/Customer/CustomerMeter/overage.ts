import { estimateMeteredCost } from '@/components/Products/ProductForm/Pricing/utils'
import { type MeteredPrice } from '@/utils/product'

// What the usage beyond a customer's credits costs at their plan's price.
// Without a price, or with credits left, there's nothing over.
export const getOverage = (
  balance: number,
  unitPrice: MeteredPrice | null,
): { amount: number; currency: string } | null => {
  if (!unitPrice || balance >= 0) return null
  return {
    amount: estimateMeteredCost(unitPrice, -balance),
    currency: unitPrice.price_currency,
  }
}
