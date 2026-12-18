import { describe, expect, it } from 'vitest'
import {
  discountedPriceLabel,
  isImported,
  isSelectable,
  needsAttention,
  reasonLinks,
  rowAmount,
  type ReviewRow,
} from './reviewRows'

const baseRow = {
  record_id: 'rec_1',
  entity: 'subscriptions' as const,
  source_id: 'sub_1',
  title: 'Subscription',
  subtitle: null,
  amount: null,
  currency: null,
  recurring_interval: null,
  reason: null,
  reason_code: null,
  reason_level: null,
  dependencies_imported: null,
}

function row(overrides: Partial<ReviewRow>): ReviewRow {
  return { ...baseRow, ...overrides } as ReviewRow
}

describe('isSelectable', () => {
  it('selects an importable, pending row with a record id', () => {
    expect(
      isSelectable(row({ status: 'importable', import_status: 'pending' })),
    ).toBe(true)
  })

  it('selects an importable row whose import_status is null (not yet staged)', () => {
    expect(
      isSelectable(row({ status: 'importable', import_status: null })),
    ).toBe(true)
  })

  it('does not select a row without a record id (price rows)', () => {
    expect(
      isSelectable(
        row({
          record_id: null,
          status: 'importable',
          import_status: 'pending',
        }),
      ),
    ).toBe(false)
  })

  it('does not select a precheck-skipped row', () => {
    expect(
      isSelectable(row({ status: 'skipped', import_status: 'pending' })),
    ).toBe(false)
  })

  it('does not select an imported row', () => {
    expect(
      isSelectable(row({ status: 'importable', import_status: 'imported' })),
    ).toBe(false)
  })

  it('does not select a subscription whose dependencies are already imported', () => {
    expect(
      isSelectable(
        row({
          status: 'importable',
          import_status: 'pending',
          dependencies_imported: true,
        }),
      ),
    ).toBe(false)
  })

  // Regression test for the reported bug: the importer ignores non-`pending`
  // records, so a row skipped at import time must not be selectable —
  // otherwise the user's selection count won't match what actually imports.
  it('does not select a row skipped at import time', () => {
    expect(
      isSelectable(row({ status: 'importable', import_status: 'skipped' })),
    ).toBe(false)
  })

  it('does not select a failed row', () => {
    expect(
      isSelectable(row({ status: 'importable', import_status: 'failed' })),
    ).toBe(false)
  })
})

describe('isImported', () => {
  it('is true when import_status is imported', () => {
    expect(isImported(row({ import_status: 'imported' }))).toBe(true)
  })

  it('is false for any other import_status', () => {
    const other: Array<ReviewRow['import_status']> = [
      'pending',
      'skipped',
      'failed',
      null,
    ]
    for (const import_status of other) {
      expect(isImported(row({ import_status }))).toBe(false)
    }
  })
})

describe('needsAttention', () => {
  it('is true for an action_required reason that is not imported', () => {
    expect(
      needsAttention(
        row({
          import_status: 'pending',
          reason_level: 'action_required',
        }),
      ),
    ).toBe(true)
  })

  it('is false when the row is imported, even with an action_required reason', () => {
    expect(
      needsAttention(
        row({
          import_status: 'imported',
          reason_level: 'action_required',
        }),
      ),
    ).toBe(false)
  })

  it('is false for an info-level reason', () => {
    expect(
      needsAttention(row({ import_status: 'pending', reason_level: 'info' })),
    ).toBe(false)
  })
})

describe('reasonLinks', () => {
  const customerHref = '/dashboard/acme/customers/cust_1'

  it('has no links without a conflicting Polar customer', () => {
    expect(
      reasonLinks(row({ reason_code: 'customer_missing_email' }), 'acme'),
    ).toEqual([])
  })

  it('sends a duplicate subscription to the Polar customer', () => {
    expect(
      reasonLinks(
        row({
          reason_code: 'customer_subscribed_on_polar',
          conflicting_customer_id: 'cust_1',
        }),
        'acme',
      ),
    ).toEqual([{ label: 'View their Polar subscription', href: customerHref }])
  })

  it('offers support for a Stripe id conflict', () => {
    expect(
      reasonLinks(
        row({
          reason_code: 'customer_stripe_id_conflict',
          conflicting_customer_id: 'cust_1',
        }),
        'acme',
      ),
    ).toEqual([
      { label: 'View Polar customer', href: customerHref },
      { label: 'Contact support', href: 'mailto:support@polar.sh' },
    ])
  })
})

describe('discounted amounts', () => {
  const discounted = row({
    amount: 299,
    currency: 'usd',
    recurring_interval: 'month',
    discounted_amount: 149,
    discount_duration: 'forever',
  })

  it('shows the renewal price after the coupon next to the list price', () => {
    expect(rowAmount(discounted)).toEqual({
      money: '$2.99',
      discounted: '$1.49',
      interval: '/mo',
    })
  })

  it('leaves rows without a discount on the list price', () => {
    expect(
      rowAmount(row({ amount: 299, currency: 'usd', discounted_amount: null }))
        ?.discounted,
    ).toBeNull()
  })

  it('labels how long the discount lasts', () => {
    expect(discountedPriceLabel(discounted)).toBe('$1.49/mo, forever')
    expect(
      discountedPriceLabel(
        row({
          ...discounted,
          discount_duration: 'repeating',
          discount_duration_in_months: 3,
        }),
      ),
    ).toBe('$1.49/mo, for 3 months from when it was applied')
  })
})
