import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import {
  formPriceToApiPrice,
  getUnitBounds,
  getUnitLabels,
  productPriceToFormPrice,
} from './product'

type FormPrice = schemas['ProductCreate']['prices'][number]

const formPrice = (overrides: Record<string, unknown>): FormPrice =>
  ({ price_currency: 'usd', ...overrides }) as unknown as FormPrice

const apiPrice = (
  overrides: Record<string, unknown>,
): schemas['ProductPrice'] =>
  ({
    id: 'price_1',
    price_currency: 'usd',
    ...overrides,
  }) as unknown as schemas['ProductPrice']

describe('formPriceToApiPrice', () => {
  it('converts a free price to a fixed price of 0', () => {
    const result = formPriceToApiPrice(formPrice({ amount_type: 'free' }))
    expect(result).toMatchObject({
      amount_type: 'fixed',
      price_amount: 0,
      price_currency: 'usd',
    })
  })

  it('leaves a paid fixed price untouched', () => {
    const price = formPrice({ amount_type: 'fixed', price_amount: 1000 })
    expect(formPriceToApiPrice(price)).toBe(price)
  })

  it('leaves a custom price untouched', () => {
    const price = formPrice({ amount_type: 'custom', minimum_amount: 50 })
    expect(formPriceToApiPrice(price)).toBe(price)
  })
})

describe('productPriceToFormPrice', () => {
  it('surfaces a fixed price of 0 as a free price', () => {
    const result = productPriceToFormPrice(
      apiPrice({ amount_type: 'fixed', price_amount: 0 }),
    )
    expect(result.amount_type).toBe('free')
    expect('price_amount' in result).toBe(false)
  })

  it('leaves a paid fixed price untouched', () => {
    const price = apiPrice({ amount_type: 'fixed', price_amount: 1000 })
    expect(productPriceToFormPrice(price)).toBe(price)
  })

  it('leaves an existing free price untouched', () => {
    const price = apiPrice({ amount_type: 'free' })
    expect(productPriceToFormPrice(price)).toBe(price)
  })
})

describe('free price round-trips through the form as fixed-0', () => {
  it('form free -> api fixed-0 -> form free', () => {
    const api = formPriceToApiPrice(formPrice({ amount_type: 'free' }))
    expect(api.amount_type).toBe('fixed')

    const backToForm = productPriceToFormPrice(api as schemas['ProductPrice'])
    expect(backToForm.amount_type).toBe('free')
  })
})

describe('getUnitLabels', () => {
  it('resolves region-scoped labels for a language-only locale', () => {
    const unit_label = {
      'sv-SE': { '=1': 'enhet', other: 'enheter' },
      'de-DE': { '=1': 'Gerät', other: 'Geräte' },
    }
    expect(getUnitLabels({ unit_label }, 'sv')).toEqual({
      unitLabel: 'enhet',
      unitLabelPlural: 'enheter',
    })
  })

  it('normalizes locale and falls back to English', () => {
    const unit_label = {
      en: { '=1': 'device', other: 'devices' },
      sv: { '=1': 'enhet', other: 'enheter' },
    }
    expect(getUnitLabels({ unit_label }, 'sv_SE')).toEqual({
      unitLabel: 'enhet',
      unitLabelPlural: 'enheter',
    })
    expect(getUnitLabels({ unit_label }, 'fr')).toEqual({
      unitLabel: 'device',
      unitLabelPlural: 'devices',
    })
  })

  it('falls back to the plural form for a missing singular', () => {
    expect(getUnitLabels({ unit_label: { en: { other: 'devices' } } })).toEqual(
      {
        unitLabel: 'devices',
        unitLabelPlural: 'devices',
      },
    )
  })
})

describe('getUnitBounds', () => {
  const unitPrice = (
    overrides: Record<string, unknown>,
    lastBound: number | null = null,
  ): schemas['ProductPriceUnitBased'] =>
    ({
      minimum_units: null,
      maximum_units: null,
      tiers: { tiers: [{ bound: lastBound, unit_amount: 100 }] },
      ...overrides,
    }) as unknown as schemas['ProductPriceUnitBased']

  it('defaults to at least one unit with no maximum', () => {
    expect(getUnitBounds(unitPrice({}))).toEqual({ min: 1, max: null })
  })

  it('uses the price minimum and maximum', () => {
    expect(
      getUnitBounds(unitPrice({ minimum_units: 5, maximum_units: 20 }, 50)),
    ).toEqual({ min: 5, max: 20 })
  })

  it('falls back to the last tier bound as the maximum', () => {
    expect(getUnitBounds(unitPrice({}, 50))).toEqual({ min: 1, max: 50 })
  })
})
