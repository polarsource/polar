import type { schemas } from '@polar-sh/client'

type DiscountLimits = Pick<
  schemas['Discount'],
  'starts_at' | 'ends_at' | 'max_redemptions' | 'redemptions_count'
> & { products: Pick<schemas['DiscountProduct'], 'id'>[] }

type LinkProduct = Pick<schemas['Product'], 'id' | 'name'>

export type PresetDiscountStatus =
  | { kind: 'not_started'; startsAt: Date }
  | { kind: 'expired'; endsAt: Date }
  | { kind: 'max_redemptions_reached'; maxRedemptions: number }
  | { kind: 'no_applicable_product' }
  | { kind: 'some_products_not_applicable'; products: LinkProduct[] }
  | {
      kind: 'active'
      endsAt: Date | null
      remainingRedemptions: number | null
    }

export const getPresetDiscountStatus = (
  discount: DiscountLimits,
  products: LinkProduct[],
  now: Date = new Date(),
): PresetDiscountStatus => {
  const startsAt = discount.starts_at ? new Date(discount.starts_at) : null
  const endsAt = discount.ends_at ? new Date(discount.ends_at) : null

  if (endsAt && endsAt < now) {
    return { kind: 'expired', endsAt }
  }

  if (
    discount.max_redemptions !== null &&
    discount.redemptions_count >= discount.max_redemptions
  ) {
    return {
      kind: 'max_redemptions_reached',
      maxRedemptions: discount.max_redemptions,
    }
  }

  if (discount.products.length > 0 && products.length > 0) {
    const applicableIds = new Set(discount.products.map(({ id }) => id))
    const notApplicable = products.filter(({ id }) => !applicableIds.has(id))
    if (notApplicable.length === products.length) {
      return { kind: 'no_applicable_product' }
    }
    if (notApplicable.length > 0) {
      return { kind: 'some_products_not_applicable', products: notApplicable }
    }
  }

  if (startsAt && startsAt > now) {
    return { kind: 'not_started', startsAt }
  }

  return {
    kind: 'active',
    endsAt,
    remainingRedemptions:
      discount.max_redemptions !== null
        ? discount.max_redemptions - discount.redemptions_count
        : null,
  }
}
