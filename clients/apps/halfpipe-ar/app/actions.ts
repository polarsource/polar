'use server'

import { randomBytes } from 'node:crypto'
import { revalidatePath } from 'next/cache'
import { redirect } from 'next/navigation'
import { buildLines, periods, sum, type Period } from '../lib/billing'
import { AGGREGATIONS, type Aggregation, type Meter } from '../lib/meters'
import { organizationKey, platform } from '../lib/platform'
import { workspace, type Workspace } from '../lib/polar'
import { polarRequest } from '../lib/rate-limit'
import type { Schedule } from '../lib/store'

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

export async function createOrganization(formData: FormData) {
  const api = platform?.organizations
  if (!api) throw new Error('Missing POLAR_PLATFORM_ID')
  const name = field(formData, 'name')
  if (name.length < 3) throw new Error('Organization name is too short')
  const body = {
    name,
    external_id: `hp_${slug(name)}_${randomBytes(6).toString('hex')}`,
  }
  const organization = await polarRequest(() => api.create(body))
  const key = organizationKey(organization.external_id)
  if (!key) throw new Error('Missing external organization ID')
  redirect(`/${key}`)
}

export async function createSchedule(
  organizationId: string,
  formData: FormData,
) {
  const org = await workspace(organizationId)
  const clientName = field(formData, 'clientName')
  const clientEmail = field(formData, 'clientEmail').toLowerCase()
  const startDate = new Date(`${field(formData, 'startDate')}T00:00:00Z`)
  if (Number.isNaN(startDate.getTime()) || startDate > new Date()) {
    throw new Error('Start date must be today or earlier')
  }

  const { meters } = await org.load()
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
  await org.ensureMeters(meters)
  await org.ensureCustomer(schedule.externalCustomerId, clientEmail, clientName)
  await org.update((state) => {
    state.schedules.push(schedule)
  })

  redirect(`/${organizationId}/schedules/${schedule.id}`)
}

const invoice = async (org: Workspace, schedule: Schedule, period: Period) => {
  const { meters } = await org.load()
  const [quantities, credits] = await Promise.all([
    org.getQuantities(schedule.externalCustomerId, period.start, period.end),
    org.getCredits(schedule.externalCustomerId, period.start, period.end),
  ])
  const lines = buildLines(schedule, meters, quantities, credits)

  await org.update((state) => {
    state.invoices.push({
      id: randomBytes(4).toString('hex'),
      number: `INV-${String(state.invoices.length + 1001)}`,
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
const billablePeriods = async (
  org: Workspace,
  schedule: Schedule,
  now: Date,
) => {
  const { invoices } = await org.load()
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

export async function invoicePeriod(
  organizationId: string,
  scheduleId: string,
  index: number,
) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const { unbilled } = await billablePeriods(org, schedule, new Date())
  const period = unbilled.find((p) => p.index === index)
  // Already invoiced, or not closed yet
  if (period) await invoice(org, schedule, period)
  revalidatePath(`/${organizationId}`, 'layout')
}

// Invoices every closed period, then ends the current one early at now so a
// new period starts
export async function runBilling(organizationId: string, scheduleId: string) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const now = new Date()
  const { unbilled, current } = await billablePeriods(org, schedule, now)
  for (const period of unbilled) {
    await invoice(org, schedule, period)
  }
  if (current.start < now)
    await invoice(org, schedule, { ...current, end: now })
  revalidatePath(`/${organizationId}`, 'layout')
}

export async function grantCredits(
  organizationId: string,
  scheduleId: string,
  formData: FormData,
) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const key = field(formData, 'meter')
  const meter = (await org.load()).meters.find((m) => m.key === key)
  if (!meter) throw new Error(`Unknown meter ${key}`)
  const units = Number(field(formData, 'units'))
  if (!Number.isInteger(units) || units <= 0) throw new Error('Invalid units')
  await org.creditMeter(schedule.externalCustomerId, meter, units)
  revalidatePath(`/${organizationId}`, 'layout')
}

export async function createMeter(organizationId: string, formData: FormData) {
  const org = await workspace(organizationId)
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
  if ((await org.load()).meters.some((m) => m.key === key)) {
    throw new Error(`A meter called ${name} already exists`)
  }

  await org.ensureMeters([meter])
  await org.update((state) => {
    state.meters.push(meter)
  })
  revalidatePath(`/${organizationId}`, 'layout')
}

export async function resetDemo(organizationId: string) {
  const org = await workspace(organizationId)
  await org.reset()
  redirect(`/${organizationId}`)
}
