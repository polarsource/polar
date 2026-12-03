'use server'

import { randomBytes } from 'node:crypto'
import { revalidatePath } from 'next/cache'
import { redirect } from 'next/navigation'
import { buildLines, periods, sum, type Period } from '../lib/billing'
import { AGGREGATIONS, type Aggregation, type Meter } from '../lib/meters'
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

  const { meters } = await load()
  const schedule: Schedule = {
    id: randomBytes(4).toString('hex'),
    clientName,
    clientEmail,
    externalCustomerId: `hp_${slug(clientName)}_${randomBytes(3).toString('hex')}`,
    startDate: startDate.toISOString(),
    baseFee: dollarsToCents(field(formData, 'baseFee')),
    rates: Object.fromEntries(
      meters.map(({ key }) => [
        key,
        dollarsToCents(field(formData, `rate_${key}`)),
      ]),
    ),
    createdAt: new Date().toISOString(),
  }

  // The only things Polar needs to know about: who the usage belongs to and
  // what to count. The contract terms stay in Halfpipe.
  await ensureMeters(meters)
  await ensureCustomer(schedule.externalCustomerId, clientEmail, clientName)
  await update((state) => {
    state.schedules.push(schedule)
  })

  redirect(`/schedules/${schedule.id}`)
}

const randomBetween = (start: Date, end: Date) =>
  new Date(start.getTime() + Math.random() * (end.getTime() - start.getTime()))

const randomValue = () => Math.round((1 + Math.random() * 14) * 10) / 10

// Counted meters get many small events, the others fewer events that each
// carry a value for the aggregated property
const generate = (
  meters: Meter[],
  start: Date,
  end: Date,
  count: (meter: Meter) => number,
) =>
  meters.flatMap((meter) =>
    Array.from({ length: count(meter) }, (): UsageEvent => ({
      meter,
      timestamp: randomBetween(start, end),
      value: meter.aggregation.func === 'count' ? undefined : randomValue(),
    })),
  )

const isCounted = (meter: Meter) => meter.aggregation.func === 'count'

const ingestInBatches = async (
  externalCustomerId: string,
  events: UsageEvent[],
) => {
  for (let i = 0; i < events.length; i += 500) {
    await ingest(externalCustomerId, events.slice(i, i + 500))
  }
}

export async function sendLiveUsage(scheduleId: string, meterKey: string) {
  const schedule = await getSchedule(scheduleId)
  const meter = (await load()).meters.find((m) => m.key === meterKey)
  if (!meter) throw new Error(`Unknown meter ${meterKey}`)
  const now = new Date()
  await ingest(
    schedule.externalCustomerId,
    generate([meter], now, now, () => (isCounted(meter) ? 100 : 3)),
  )
  revalidatePath('/', 'layout')
}

// One second of simulated live traffic: 0 to 20 events per counted meter,
// and now and then one for the others
export async function simulateTick(scheduleId: string) {
  const schedule = await getSchedule(scheduleId)
  const { meters } = await load()
  const now = new Date()
  const events = generate(
    meters,
    new Date(now.getTime() - 1000),
    now,
    (meter) =>
      isCounted(meter)
        ? Math.floor(Math.random() * 21)
        : Math.random() < 0.1
          ? 1
          : 0,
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
  const { invoices, meters } = await load()

  const events = periods(schedule, invoices, now).flatMap(({ start, end }) =>
    generate(meters, start, end > now ? now : end, (meter) =>
      isCounted(meter)
        ? 200 + Math.floor(Math.random() * 600)
        : 10 + Math.floor(Math.random() * 30),
    ),
  )
  await ingestInBatches(schedule.externalCustomerId, events)
  revalidatePath('/', 'layout')
}

const invoice = async (schedule: Schedule, period: Period) => {
  const { meters } = await load()
  const [quantities, credits] = await Promise.all([
    getQuantities(schedule.externalCustomerId, period.start, period.end),
    getCredits(schedule.externalCustomerId, period.start, period.end),
  ])
  const lines = buildLines(schedule, meters, quantities, credits)

  await update((state) => {
    state.invoices.push({
      id: randomBytes(4).toString('hex'),
      number: `NS-${String(state.invoices.length + 1001)}`,
      scheduleId: schedule.id,
      periodStart: period.start.toISOString(),
      periodEnd: period.end.toISOString(),
      quantities,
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
  const key = field(formData, 'meter')
  const meter = (await load()).meters.find((m) => m.key === key)
  if (!meter) throw new Error(`Unknown meter ${key}`)
  const units = Number(field(formData, 'units'))
  if (!Number.isInteger(units) || units <= 0) throw new Error('Invalid units')
  await creditMeter(schedule.externalCustomerId, meter, units)
  revalidatePath('/', 'layout')
}

export async function createMeter(formData: FormData) {
  const name = field(formData, 'name')
  const key = slug(name)
  if (!key) throw new Error('Name needs a letter or digit')
  const func = field(formData, 'func') as Aggregation['func']
  if (!AGGREGATIONS.includes(func))
    throw new Error(`Unknown aggregation ${func}`)
  const aggregation: Aggregation =
    func === 'count'
      ? { func }
      : { func, property: field(formData, 'property') }

  const meter: Meter = {
    key,
    name,
    event: field(formData, 'event'),
    unit: field(formData, 'unit'),
    aggregation,
    rate: dollarsToCents(field(formData, 'rate')),
  }
  if ((await load()).meters.some((m) => m.key === key)) {
    throw new Error(`A meter called ${name} already exists`)
  }

  await ensureMeters([meter])
  await update((state) => {
    state.meters.push(meter)
  })
  revalidatePath('/', 'layout')
}

export async function resetDemo() {
  await reset()
  redirect('/')
}
