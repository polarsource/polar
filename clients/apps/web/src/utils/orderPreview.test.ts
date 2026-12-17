import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import {
  classifyItem,
  itemsOfKind,
  meterCycleOrder,
  prorationItems,
  renewalOrder,
  stopsCollection,
  sumItems,
  summarizeChange,
  voidedDueAmount,
} from './orderPreview'

const proration = (amount: number, tax_amount = 0) =>
  createOrderPreviewItem({
    proration: true,
    label: `Proration ${amount}`,
    amount,
    tax_amount,
  })

const prices = [
  { id: 'price-fixed', amount_type: 'fixed' },
  { id: 'price-metered-unit', amount_type: 'metered_unit' },
  { id: 'price-metered-tiers', amount_type: 'metered_tiers' },
] as schemas['ProductPrice'][]

const renewal = createOrderPreview({
  billing_reason: 'subscription_cycle',
  items: [
    createOrderPreviewItem({ product_price_id: 'price-fixed', amount: 1000 }),
    createOrderPreviewItem({ product_price_id: 'price-next', amount: 500 }),
    createOrderPreviewItem({
      product_price_id: 'price-metered-unit',
      amount: 300,
    }),
    createOrderPreviewItem({
      product_price_id: 'price-metered-tiers',
      amount: 100,
    }),
    proration(-200, -20),
  ],
})
const meterCycle = createOrderPreview({
  billing_reason: 'subscription_meter_cycle',
  items: [
    createOrderPreviewItem({
      product_price_id: 'price-metered-unit',
      amount: 300,
    }),
  ],
})

describe('classifyItem', () => {
  it('classifies prorations by their flag, before their price', () => {
    expect(
      classifyItem(
        createOrderPreviewItem({
          proration: true,
          product_price_id: 'price-metered-unit',
        }),
        prices,
      ),
    ).toBe('proration')
  })

  it.each(['price-metered-unit', 'price-metered-tiers'])(
    'classifies an item on the metered price %s as metered',
    (priceId) => {
      expect(
        classifyItem(
          createOrderPreviewItem({ product_price_id: priceId }),
          prices,
        ),
      ).toBe('metered')
    },
  )

  it.each([
    ['a static price', 'price-fixed'],
    ['a price the subscription does not list', 'price-next'],
    ['no price', null],
  ])('classifies an item on %s as recurring', (_, priceId) => {
    expect(
      classifyItem(
        createOrderPreviewItem({ product_price_id: priceId }),
        prices,
      ),
    ).toBe('recurring')
  })
})

describe('itemsOfKind, sumItems and prorationItems', () => {
  it('filters and sums the items of a kind', () => {
    expect(itemsOfKind(renewal, 'metered', prices)).toHaveLength(2)
    expect(sumItems(renewal, 'recurring', prices)).toBe(1500)
    expect(sumItems(renewal, 'metered', prices)).toBe(400)
    expect(sumItems(renewal, 'proration', prices)).toBe(-200)
    expect(prorationItems(renewal).map((item) => item.amount)).toEqual([-200])
  })

  it('treats a missing order as empty', () => {
    expect(itemsOfKind(null, 'recurring', prices)).toEqual([])
    expect(sumItems(undefined, 'recurring', prices)).toBe(0)
    expect(prorationItems(null)).toEqual([])
  })
})

describe('renewalOrder and meterCycleOrder', () => {
  it('picks each upcoming order by billing reason', () => {
    const preview = createOrderPreviewResponse({
      upcoming_orders: [meterCycle, renewal],
    })
    expect(renewalOrder(preview)).toBe(renewal)
    expect(meterCycleOrder(preview)).toBe(meterCycle)
  })

  it('returns null when nothing is upcoming', () => {
    const preview = createOrderPreviewResponse()
    expect(renewalOrder(preview)).toBeNull()
    expect(meterCycleOrder(preview)).toBeNull()
  })
})

describe('stopsCollection and voidedDueAmount', () => {
  it('sums the due amount of the voided orders', () => {
    const preview = createOrderPreviewResponse({
      voided_orders: [
        { due_amount: 1500 },
        { due_amount: 500 },
      ] as schemas['Order'][],
    })
    expect(stopsCollection(preview)).toBe(true)
    expect(voidedDueAmount(preview)).toBe(2000)
  })

  it('reports nothing when no order is voided', () => {
    const preview = createOrderPreviewResponse()
    expect(stopsCollection(preview)).toBe(false)
    expect(voidedDueAmount(preview)).toBeNull()
  })
})

describe('summarizeChange', () => {
  it('reads the order billed now', () => {
    const immediate = createOrderPreview({
      billing_reason: 'subscription_update',
      items: [proration(-1000), proration(3000)],
      total_amount: 2200,
      due_amount: 1200,
    })
    const summary = summarizeChange(
      createOrderPreviewResponse({
        proration_behavior: 'invoice',
        immediate_order: immediate,
        upcoming_orders: [meterCycle, renewal],
      }),
    )
    expect(summary.prorations).toHaveLength(2)
    expect(summary.totalAmount).toBe(2200)
    expect(summary.dueAmount).toBe(1200)
  })

  it('keeps a credit billed now', () => {
    const summary = summarizeChange(
      createOrderPreviewResponse({
        proration_behavior: 'invoice',
        immediate_order: createOrderPreview({
          items: [proration(-500)],
          total_amount: -500,
          due_amount: 0,
        }),
      }),
    )
    expect(summary.totalAmount).toBe(-500)
  })

  it.each(['prorate', 'next_period'] as const)(
    'sums the renewal prorations with their tax under %s',
    (prorationBehavior) => {
      const summary = summarizeChange(
        createOrderPreviewResponse({
          proration_behavior: prorationBehavior,
          upcoming_orders: [meterCycle, renewal],
        }),
      )
      expect(summary.prorations.map((item) => item.amount)).toEqual([-200])
      expect(summary.totalAmount).toBe(-220)
    },
  )

  it('ignores the usage billed before the change', () => {
    const summary = summarizeChange(
      createOrderPreviewResponse({
        proration_behavior: 'prorate',
        upcoming_orders: [
          createOrderPreview({
            billing_reason: 'subscription_meter_cycle',
            items: [proration(999)],
          }),
          renewal,
        ],
      }),
    )
    expect(summary.totalAmount).toBe(-220)
  })
})
