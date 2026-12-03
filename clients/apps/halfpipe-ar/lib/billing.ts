import { METER_KEYS, METERS, type MeterKey } from './meters'
import type { Invoice, InvoiceLine, Schedule } from './store'

// Monthly periods anchored on the schedule's start date, in UTC. An invoice
// run early ends its period there and re-anchors the following ones. This is
// Halfpipe's logic: Polar never knows when a period starts or ends.

const addMonths = (date: Date, months: number) => {
  const result = new Date(date)
  const day = result.getUTCDate()
  result.setUTCDate(1)
  result.setUTCMonth(result.getUTCMonth() + months)
  const lastDay = new Date(
    Date.UTC(result.getUTCFullYear(), result.getUTCMonth() + 1, 0),
  ).getUTCDate()
  result.setUTCDate(Math.min(day, lastDay))
  return result
}

export type Period = { index: number; start: Date; end: Date }

// Every period up to and including the current one
export const periods = (
  schedule: Schedule,
  invoices: Invoice[],
  now = new Date(),
): Period[] => {
  const result: Period[] = []
  let anchor = new Date(schedule.startDate)
  let months = 0
  let start = anchor
  for (let index = 0; ; index++) {
    const scheduled = addMonths(anchor, months + 1)
    const invoice = invoices.find(
      (i) =>
        i.scheduleId === schedule.id && i.periodStart === start.toISOString(),
    )
    const end = invoice ? new Date(invoice.periodEnd) : scheduled
    result.push({ index, start, end })
    if (end > now) return result
    if (end.getTime() === scheduled.getTime()) {
      months++
    } else {
      anchor = end
      months = 0
    }
    start = end
  }
}

export const currentPeriod = (
  schedule: Schedule,
  invoices: Invoice[],
  now = new Date(),
) => periods(schedule, invoices, now).at(-1)!

// Credits only offset usage in their own period, never below zero
export const appliedCredits = (
  quantities: Record<MeterKey, number>,
  credits: Record<MeterKey, number>,
) =>
  Object.fromEntries(
    METER_KEYS.map((key) => [
      key,
      Math.min(Math.max(credits[key], 0), quantities[key]),
    ]),
  ) as Record<MeterKey, number>

export const buildLines = (
  schedule: Schedule,
  quantities: Record<MeterKey, number>,
  credits: Record<MeterKey, number>,
): InvoiceLine[] => [
  {
    label: 'Platform fee',
    quantity: null,
    unitAmount: null,
    amount: schedule.baseFee,
  },
  ...METER_KEYS.map((key) => ({
    label: METERS[key].name,
    quantity: quantities[key],
    unitAmount: schedule.rates[key],
    amount: Math.round(quantities[key] * schedule.rates[key]),
  })),
  ...METER_KEYS.filter((key) => credits[key] > 0).map((key) => {
    const applied = appliedCredits(quantities, credits)[key]
    return {
      label: `${METERS[key].name} credit`,
      quantity: -applied,
      unitAmount: schedule.rates[key],
      amount: -Math.round(applied * schedule.rates[key]),
    }
  }),
]

export const sum = (lines: InvoiceLine[]) =>
  lines.reduce((total, line) => total + line.amount, 0)

export const formatMoney = (cents: number, maximumFractionDigits = 2) =>
  new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'usd',
    maximumFractionDigits,
  }).format(cents / 100)

export const formatDate = (date: Date | string) =>
  new Date(date).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  })
