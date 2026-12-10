import { buildCustomerDashboardPath } from '@/utils/customer'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'

export type ReviewRow = schemas['MerchantMigrationRecordItem']
export type ReviewEntity = ReviewRow['entity']

const SINGULAR_LABELS: Record<ReviewEntity, string> = {
  subscriptions: 'Subscription',
  customers: 'Customer',
  products: 'Product',
  prices: 'Price',
  discounts: 'Discount',
}

export function entityLabelSingular(entity: ReviewEntity): string {
  return SINGULAR_LABELS[entity]
}

// The importer ignores records that aren't pending, so every settled ledger
// status is unselectable. Must match the summary's `selectable` count, or the
// ticked rows and the "Import N records" count disagree.
export function isSelectable(row: ReviewRow): boolean {
  return (
    row.record_id != null &&
    row.status === 'importable' &&
    !row.dependencies_imported &&
    row.import_status !== 'imported' &&
    row.import_status !== 'skipped' &&
    row.import_status !== 'failed'
  )
}

export function isImported(row: ReviewRow): boolean {
  return row.import_status === 'imported'
}

// Something the merchant has to fix, as opposed to a note they only read.
export function needsAttention(row: ReviewRow): boolean {
  return row.reason_level === 'action_required' && !isImported(row)
}

export interface ReasonLink {
  label: string
  href: string
}

// A clash with an existing Polar customer. The merchant can settle a duplicate
// subscription themselves; anything else needs support to move the customer.
export function reasonLinks(
  row: ReviewRow,
  organizationSlug: string,
): ReasonLink[] {
  if (!row.conflicting_customer_id) return []
  const customerHref = buildCustomerDashboardPath(organizationSlug, {
    id: row.conflicting_customer_id,
  })
  if (row.reason_code === 'customer_subscribed_on_polar') {
    return [{ label: 'View their Polar subscription', href: customerHref }]
  }
  return [
    { label: 'View Polar customer', href: customerHref },
    { label: 'Contact support', href: 'mailto:support@polar.sh' },
  ]
}

const INTERVAL_ABBREVIATION: Record<string, string> = {
  day: '/day',
  week: '/wk',
  month: '/mo',
  year: '/yr',
}

const formatAmount = formatCurrency('accounting', 'en-US')

export interface RowAmount {
  money: string
  discounted: string | null
  interval: string | null
}

// The row's money is a co-primary datum: a formatted amount and, for recurring
// prices, a billing interval abbreviation kept separate so the amounts can align
// their decimals down the column. `discounted` is what the next renewal costs
// once the kept coupon applies. Rows without a price (customers) return null.
export function rowAmount(row: ReviewRow): RowAmount | null {
  if (row.amount == null || !row.currency) return null
  const money = formatAmount(row.amount, row.currency)
  const discounted =
    row.discounted_amount != null && row.discounted_amount !== row.amount
      ? formatAmount(row.discounted_amount, row.currency)
      : null
  const interval = row.recurring_interval
    ? (INTERVAL_ABBREVIATION[row.recurring_interval] ?? null)
    : null
  return { money, discounted, interval }
}

export function discountDurationLabel(row: ReviewRow): string | null {
  switch (row.discount_duration) {
    case 'forever':
      return 'forever'
    case 'once':
      return 'for the next renewal'
    case 'repeating':
      return row.discount_duration_in_months
        ? `for ${row.discount_duration_in_months} ${row.discount_duration_in_months === 1 ? 'month' : 'months'} from when it was applied`
        : null
    default:
      return null
  }
}

export function discountedPriceLabel(row: ReviewRow): string | null {
  const amount = rowAmount(row)
  if (!amount?.discounted) return null
  const duration = discountDurationLabel(row)
  const price = `${amount.discounted}${amount.interval ?? ''}`
  return duration ? `${price}, ${duration}` : price
}
