import {
  createOrderPreview,
  createOrderPreviewItem,
  createOrderPreviewResponse,
} from '@/test-utils/orderPreview'
import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import {
  itemsOfType,
  meterCycleOrder,
  renewalOrder,
  stopsCollection,
  sumItems,
  summarizeChange,
  voidedDueAmount,
} from './orderPreview'

const proration = (amount: number, tax_amount = 0) =>
  createOrderPreviewItem({
    type: 'proration',
    proration: true,
    label: `Proration ${amount}`,
    amount,
    tax_amount,
  })

const renewal = createOrderPreview({
  billing_reason: 'subscription_cycle',
  items: [
    createOrderPreviewItem({ type: 'recurring', amount: 1000 }),
    createOrderPreviewItem({ type: 'recurring', amount: 500 }),
    createOrderPreviewItem({ type: 'metered', amount: 300 }),
    proration(-200, -20),
  ],
})
const meterCycle = createOrderPreview({
  billing_reason: 'subscription_meter_cycle',
  items: [createOrderPreviewItem({ type: 'metered', amount: 300 })],
})

describe('itemsOfType and sumItems', () => {
  it('filters and sums the items of a type', () => {
    expect(itemsOfType(renewal, 'metered')).toHaveLength(1)
    expect(sumItems(renewal, 'recurring')).toBe(1500)
    expect(sumItems(renewal, 'proration')).toBe(-200)
  })

  it('treats a missing order as empty', () => {
    expect(itemsOfType(null, 'recurring')).toEqual([])
    expect(sumItems(undefined, 'recurring')).toBe(0)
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
