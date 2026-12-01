import { describe, expect, test } from 'vitest'
import type { AppliedEntry, LoadedConfig } from '@/schemas/BillingConfig'
import { newVersions } from '@/utils/billing-config/versions'

const input = {
  meters: [{ external_id: 'calls' }],
  custom_fields: [{ slug: 'company' }],
  benefits: [
    { external_id: 'credits', properties: { meter: 'calls', units: 10 } },
  ],
  products: [
    {
      external_id: 'pro',
      name: 'Pro',
      prices: [
        { amount_type: 'fixed', price_amount: 2500 },
        { amount_type: 'metered_unit', meter: 'calls' },
      ],
      benefits: ['credits'],
      custom_fields: [{ field: 'company' }],
    },
  ],
}

const config: LoadedConfig = {
  file: 'polar.json',
  source: JSON.stringify(input),
  input,
  generated: false,
}

const unchanged = (field: string, value: unknown) => ({
  field,
  before: value,
  after: value,
})

const updated = (
  section: string,
  id: string,
  diff: AppliedEntry['diff'],
): AppliedEntry => ({ section, id, action: 'updated', diff })

const causeOf = (planned: ReadonlyArray<AppliedEntry>) =>
  newVersions(config, planned, new Map()).at(-1)?.cause

describe('newVersions', () => {
  test('points at the first value that changed', () => {
    expect(
      causeOf([
        updated('products', 'pro', [
          {
            field: 'prices',
            before: [{ amount_type: 'fixed', price_amount: 2000 }],
            after: [{ amount_type: 'fixed', price_amount: 2500 }],
          },
        ]),
      ]),
    ).toEqual({
      description: 'price changed',
      path: ['products', 0, 'prices', 0, 'price_amount'],
      got: 2500,
      target: 'value',
    })
  })

  test('counts the other fields that changed', () => {
    expect(
      causeOf([
        updated('products', 'pro', [
          { field: 'name', before: 'Old', after: 'Pro' },
          { field: 'visibility', before: 'private', after: 'public' },
          { field: 'metadata', before: {}, after: { tier: 'b' } },
          unchanged('benefits', ['credits']),
        ]),
      ]),
    ).toMatchObject({
      description: 'name and 2 more fields changed',
      path: ['products', 0, 'name'],
      got: 'Pro',
    })
  })

  test('points at the key of a list that grew', () => {
    expect(
      causeOf([
        updated('products', 'pro', [
          {
            field: 'prices',
            before: [{ amount_type: 'fixed', price_amount: 2500 }],
            after: input.products[0]?.prices,
          },
        ]),
      ]),
    ).toEqual({
      description: 'price changed',
      path: ['products', 0, 'prices'],
      got: undefined,
      target: 'key',
    })
  })

  test('names the changed field of a benefit by its property', () => {
    expect(
      causeOf([
        updated('benefits', 'credits', [
          {
            field: 'properties',
            before: { meter: 'calls', units: 5 },
            after: { meter: 'calls', units: 10 },
          },
        ]),
      ]),
    ).toMatchObject({
      description: 'units changed',
      path: ['benefits', 0, 'properties', 'units'],
    })
  })

  test('points at the meter a product bills when only the meter changed', () => {
    expect(
      causeOf([
        updated('meters', 'calls', [
          { field: 'name', before: 'Calls', after: 'API calls' },
        ]),
        updated('products', 'pro', [
          unchanged('prices', input.products[0]?.prices),
        ]),
      ]),
    ).toEqual({
      description: 'uses meter calls, which changed',
      path: ['products', 0, 'prices', 1, 'meter'],
      got: 'calls',
      target: 'value',
    })
  })

  test('points at the granted benefit or attached custom field that changed', () => {
    expect(
      causeOf([
        updated('benefits', 'credits', [
          { field: 'description', before: 'A', after: 'B' },
        ]),
        updated('products', 'pro', [unchanged('benefits', ['credits'])]),
      ]),
    ).toMatchObject({
      description: 'uses benefit credits, which changed',
      path: ['products', 0, 'benefits', 0],
    })
    expect(
      causeOf([
        updated('custom_fields', 'company', [
          { field: 'name', before: 'Firm', after: 'Company' },
        ]),
        updated('products', 'pro', [unchanged('custom_fields', [])]),
      ]),
    ).toMatchObject({
      description: 'uses custom field company, which changed',
      path: ['products', 0, 'custom_fields', 0, 'field'],
    })
  })

  test('falls back to the external ID when the change is not in the file', () => {
    expect(
      causeOf([
        updated('products', 'pro', [
          { field: 'trial_interval', before: null, after: 'day' },
        ]),
      ]),
    ).toEqual({
      description: 'a field changed',
      path: ['products', 0, 'external_id'],
      target: 'value',
    })
  })
})
