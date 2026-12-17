'use server'

import { revalidatePath } from 'next/cache'
import { periods } from '../lib/billing'
import type { Meter, UsageEvent } from '../lib/meters'
import { workspace, type Workspace } from '../lib/polar'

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
  org: Workspace,
  externalCustomerId: string,
  events: UsageEvent[],
) => {
  for (let i = 0; i < events.length; i += 500) {
    await org.ingest('backfill', externalCustomerId, events.slice(i, i + 500))
  }
}

export async function sendLiveUsage(
  organizationId: string,
  scheduleId: string,
  meterKey: string,
) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const meter = (await org.load()).meters.find((m) => m.key === meterKey)
  if (!meter) throw new Error(`Unknown meter ${meterKey}`)
  const now = new Date()
  await org.ingest(
    'live',
    schedule.externalCustomerId,
    generate([meter], now, now, () => (isCounted(meter) ? 100 : 3)),
  )
  revalidatePath(`/${organizationId}`, 'layout')
}

// One second of simulated live traffic: 0 to 20 events per counted meter,
// and now and then one for the others
export async function simulateTick(organizationId: string, scheduleId: string) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const { meters } = await org.load()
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
  await org.ingest('live', schedule.externalCustomerId, events)
  revalidatePath(`/${organizationId}`, 'layout')
}

// Simulates the client having used the product since the contract started
export async function backfillUsage(
  organizationId: string,
  scheduleId: string,
) {
  const org = await workspace(organizationId)
  const schedule = await org.getSchedule(scheduleId)
  const now = new Date()
  const { invoices, meters } = await org.load()

  const events = periods(schedule, invoices, now).flatMap(({ start, end }) =>
    generate(meters, start, end > now ? now : end, (meter) =>
      isCounted(meter)
        ? 200 + Math.floor(Math.random() * 600)
        : 10 + Math.floor(Math.random() * 30),
    ),
  )
  await ingestInBatches(org, schedule.externalCustomerId, events)
  revalidatePath(`/${organizationId}`, 'layout')
}
