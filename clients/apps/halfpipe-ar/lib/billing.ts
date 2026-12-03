import type { Meter } from './meters'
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

export const rateFor = (schedule: Schedule, meter: Meter) =>
  schedule.rates[meter.key] ?? meter.rate

// Credits only offset usage in their own period, never below zero
export const appliedCredits = (
  meters: Meter[],
  quantities: Record<string, number>,
  credits: Record<string, number>,
) =>
  Object.fromEntries(
    meters.map(({ key }) => [
      key,
      Math.min(Math.max(credits[key], 0), quantities[key]),
    ]),
  )

export const buildLines = (
  schedule: Schedule,
  meters: Meter[],
  quantities: Record<string, number>,
  credits: Record<string, number>,
): InvoiceLine[] => {
  const applied = appliedCredits(meters, quantities, credits)
  return [
    {
      label: 'Platform fee',
      quantity: null,
      unitAmount: null,
      amount: schedule.baseFee,
    },
    ...meters.map((meter) => ({
      label: meter.name,
      quantity: quantities[meter.key],
      unitAmount: rateFor(schedule, meter),
      amount: Math.round(quantities[meter.key] * rateFor(schedule, meter)),
    })),
    ...meters
      .filter(({ key }) => credits[key] > 0)
      .map((meter) => ({
        label: `${meter.name} credit`,
        quantity: -applied[meter.key],
        unitAmount: rateFor(schedule, meter),
        amount: -Math.round(applied[meter.key] * rateFor(schedule, meter)),
      })),
  ]
}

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
