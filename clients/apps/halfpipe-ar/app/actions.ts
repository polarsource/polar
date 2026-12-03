'use server'

import { randomBytes } from 'node:crypto'
import { revalidatePath } from 'next/cache'
import { redirect } from 'next/navigation'
import { buildLines, periods, sum, type Period } from '../lib/billing'
import { METER_KEYS, type MeterKey } from '../lib/meters'
import {
  creditMeter,
  ensureCustomer,
  ensureMeters,
  getCredits,
  getQuantities,
  ingest,
  type UsageEvent,
} from '../lib/polar'
import { load, reset, update, type Schedule } from '../lib/store'

const getSchedule = async (id: string) => {
  const schedule = (await load()).schedules.find((s) => s.id === id)
  if (!schedule) throw new Error(`Unknown schedule ${id}`)
  return schedule
}

const field = (formData: FormData, name: string) => {
  const value = formData.get(name)
  if (typeof value !== 'string' || value.trim() === '') {
    throw new Error(`Missing ${name}`)
  }
  return value.trim()
}

const dollarsToCents = (value: string) => {
  const cents = Number(value) * 100
  if (!Number.isFinite(cents) || cents < 0) throw new Error('Invalid amount')
  return cents
}

const slug = (value: string) =>
  value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '')
    .slice(0, 24)

export async function createSchedule(formData: FormData) {
  const clientName = field(formData, 'clientName')
  const clientEmail = field(formData, 'clientEmail').toLowerCase()
  const startDate = new Date(`${field(formData, 'startDate')}T00:00:00Z`)
  if (Number.isNaN(startDate.getTime()) || startDate > new Date()) {
    throw new Error('Start date must be today or earlier')
  }

  const schedule: Schedule = {
    id: randomBytes(4).toString('hex'),
    clientName,
    clientEmail,
    externalCustomerId: `hp_${slug(clientName)}_${randomBytes(3).toString('hex')}`,
    startDate: startDate.toISOString(),
    baseFee: dollarsToCents(field(formData, 'baseFee')),
    rates: {
      // Entered per 1,000 calls, stored per call
      api_calls: dollarsToCents(field(formData, 'apiCallsRate')) / 1000,
      compute_minutes: dollarsToCents(field(formData, 'computeRate')),
    },
    createdAt: new Date().toISOString(),
  }

  // The only things Polar needs to know about: who the usage belongs to and
  // what to count. The contract terms stay in Halfpipe.
  await ensureMeters()
  await ensureCustomer(schedule.externalCustomerId, clientEmail, clientName)
  await update((state) => {
    state.schedules.push(schedule)
  })

  redirect(`/schedules/${schedule.id}`)
}

const randomBetween = (start: Date, end: Date) =>
  new Date(start.getTime() + Math.random() * (end.getTime() - start.getTime()))

const minutes = () => Math.round((1 + Math.random() * 14) * 10) / 10

const generate = (start: Date, end: Date, apiCalls: number, jobs: number) => [
  ...Array.from({ length: apiCalls }, (): UsageEvent => ({
    meter: 'api_calls',
    timestamp: randomBetween(start, end),
  })),
  ...Array.from({ length: jobs }, (): UsageEvent => ({
    meter: 'compute_minutes',
    timestamp: randomBetween(start, end),
    minutes: minutes(),
  })),
]

const ingestInBatches = async (
  externalCustomerId: string,
  events: UsageEvent[],
) => {
  for (let i = 0; i < events.length; i += 500) {
    await ingest(externalCustomerId, events.slice(i, i + 500))
  }
}

export async function sendLiveUsage(
  scheduleId: string,
  kind: 'api' | 'compute',
) {
  const schedule = await getSchedule(scheduleId)
  const now = new Date()
  const events: UsageEvent[] =
    kind === 'api'
      ? Array.from({ length: 100 }, () => ({
          meter: 'api_calls',
          timestamp: now,
        }))
      : Array.from({ length: 3 }, () => ({
          meter: 'compute_minutes',
          timestamp: now,
          minutes: minutes(),
        }))
  await ingest(schedule.externalCustomerId, events)
  revalidatePath('/', 'layout')
}

// One second of simulated live traffic: 0 to 20 API calls, and now and then
// a compute job
export async function simulateTick(scheduleId: string) {
  const schedule = await getSchedule(scheduleId)
  const now = new Date()
  const events = generate(
    new Date(now.getTime() - 1000),
    now,
    Math.floor(Math.random() * 21),
    Math.random() < 0.1 ? 1 : 0,
  )
  // A quiet second: nothing to send
  if (events.length === 0) return
  await ingest(schedule.externalCustomerId, events)
  revalidatePath('/', 'layout')
}

// Simulates the client having used the product since the contract started
export async function backfillUsage(scheduleId: string) {
  const schedule = await getSchedule(scheduleId)
  const now = new Date()
  const { invoices } = await load()

  const events = periods(schedule, invoices, now).flatMap(({ start, end }) =>
    generate(
      start,
      end > now ? now : end,
      200 + Math.floor(Math.random() * 600),
      10 + Math.floor(Math.random() * 30),
    ),
  )
  await ingestInBatches(schedule.externalCustomerId, events)
  revalidatePath('/', 'layout')
}

const invoice = async (schedule: Schedule, period: Period) => {
  const [quantities, credits] = await Promise.all([
    getQuantities(schedule.externalCustomerId, period.start, period.end),
    getCredits(schedule.externalCustomerId, period.start, period.end),
  ])
  const lines = buildLines(schedule, quantities, credits)

  await update((state) => {
    state.invoices.push({
      id: randomBytes(4).toString('hex'),
      number: `NS-${String(state.invoices.length + 1001)}`,
      scheduleId: schedule.id,
      periodStart: period.start.toISOString(),
      periodEnd: period.end.toISOString(),
      quantities: Object.fromEntries(
        METER_KEYS.map((key) => [key, quantities[key]]),
      ) as typeof quantities,
      lines,
      total: sum(lines),
      issuedAt: new Date().toISOString(),
    })
  })
}

// Closed periods without an invoice, and the current one
const billablePeriods = async (schedule: Schedule, now: Date) => {
  const { invoices } = await load()
  const all = periods(schedule, invoices, now)
  const current = all.pop()!
  const billed = new Set(
    invoices
      .filter((i) => i.scheduleId === schedule.id)
      .map((i) => i.periodStart),
  )
  return {
    unbilled: all.filter((p) => !billed.has(p.start.toISOString())),
    current,
  }
}

export async function invoicePeriod(scheduleId: string, index: number) {
  const schedule = await getSchedule(scheduleId)
  const { unbilled } = await billablePeriods(schedule, new Date())
  const period = unbilled.find((p) => p.index === index)
  // Already invoiced, or not closed yet
  if (period) await invoice(schedule, period)
  revalidatePath('/', 'layout')
}

// Invoices every closed period, then ends the current one early at now so a
// new period starts
export async function runBilling(scheduleId: string) {
  const schedule = await getSchedule(scheduleId)
  const now = new Date()
  const { unbilled, current } = await billablePeriods(schedule, now)
  for (const period of unbilled) {
    await invoice(schedule, period)
  }
  if (current.start < now) await invoice(schedule, { ...current, end: now })
  revalidatePath('/', 'layout')
}

export async function grantCredits(scheduleId: string, formData: FormData) {
  const schedule = await getSchedule(scheduleId)
  const meter = field(formData, 'meter') as MeterKey
  if (!METER_KEYS.includes(meter)) throw new Error(`Unknown meter ${meter}`)
  const units = Number(field(formData, 'units'))
  if (!Number.isInteger(units) || units <= 0) throw new Error('Invalid units')
  await creditMeter(schedule.externalCustomerId, meter, units)
  revalidatePath('/', 'layout')
}

export async function resetDemo() {
  await reset()
  redirect('/')
}
