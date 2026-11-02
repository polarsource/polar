import { METER_KEYS, METERS, type MeterKey } from './meters'
import type { InvoiceLine, Schedule } from './store'

// Monthly periods anchored on the schedule's start date, in UTC. This is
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

export const periodAt = (schedule: Schedule, index: number): Period => {
  const anchor = new Date(schedule.startDate)
  return {
    index,
    start: addMonths(anchor, index),
    end: addMonths(anchor, index + 1),
  }
}

export const currentPeriod = (schedule: Schedule, now = new Date()) => {
  let index = 0
  while (periodAt(schedule, index + 1).start <= now) index++
  return periodAt(schedule, index)
}

// Periods that ended and can be invoiced
export const closedPeriods = (schedule: Schedule, now = new Date()) => {
  const { index } = currentPeriod(schedule, now)
  return Array.from({ length: index }, (_, i) => periodAt(schedule, i))
}

export const buildLines = (
  schedule: Schedule,
  quantities: Record<MeterKey, number>,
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
