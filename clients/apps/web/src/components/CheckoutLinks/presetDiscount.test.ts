import { describe, expect, it } from 'vitest'
import { getPresetDiscountStatus } from './presetDiscount'

const now = new Date('2026-06-15T12:00:00Z')

const discount = {
  starts_at: null,
  ends_at: null,
  max_redemptions: null,
  redemptions_count: 0,
  products: [],
}

const productA = { id: 'a', name: 'Product A' }
const productB = { id: 'b', name: 'Product B' }

describe('getPresetDiscountStatus', () => {
  it('is active without limits', () => {
    expect(getPresetDiscountStatus(discount, [productA], now)).toEqual({
      kind: 'active',
      endsAt: null,
      remainingRedemptions: null,
    })
  })

  it('reports when an active discount stops applying', () => {
    expect(
      getPresetDiscountStatus(
        {
          ...discount,
          ends_at: '2026-07-01T00:00:00Z',
          max_redemptions: 10,
          redemptions_count: 4,
        },
        [productA],
        now,
      ),
    ).toEqual({
      kind: 'active',
      endsAt: new Date('2026-07-01T00:00:00Z'),
      remainingRedemptions: 6,
    })
  })

  it('detects an expired discount', () => {
    expect(
      getPresetDiscountStatus(
        { ...discount, ends_at: '2026-06-01T00:00:00Z' },
        [productA],
        now,
      ).kind,
    ).toBe('expired')
  })

  it('detects a discount that has not started', () => {
    expect(
      getPresetDiscountStatus(
        { ...discount, starts_at: '2026-07-01T00:00:00Z' },
        [productA],
        now,
      ).kind,
    ).toBe('not_started')
  })

  it('detects a discount that reached its redemption limit', () => {
    expect(
      getPresetDiscountStatus(
        { ...discount, max_redemptions: 5, redemptions_count: 5 },
        [productA],
        now,
      ).kind,
    ).toBe('max_redemptions_reached')
  })

  it('detects a discount that applies to none of the products', () => {
    expect(
      getPresetDiscountStatus(
        { ...discount, products: [productB] },
        [productA],
        now,
      ).kind,
    ).toBe('no_applicable_product')
  })

  it('lists the products a discount does not apply to', () => {
    expect(
      getPresetDiscountStatus(
        { ...discount, products: [productB] },
        [productA, productB],
        now,
      ),
    ).toEqual({ kind: 'some_products_not_applicable', products: [productA] })
  })
})
