import { errors } from '@polar-sh/sdk/2027-01'
import type { Period } from './billing'
import { meterExternalId, type Meter } from './meters'
import { connect } from './platform'
import { polarRequest } from './rate-limit'

export type Workspace = Awaited<ReturnType<typeof workspace>>

export async function workspace(organizationId: string) {
  const { sdk, load, call, meterIds, previews, ...local } =
    await connect(organizationId)

  const ensureMeter = (meter: Meter) => {
    const cached = meterIds.get(meter.key)
    if (cached) return cached
    previews.clear()
    const pending = resolveMeter(meter).catch((error) => {
      meterIds.delete(meter.key)
      throw error
    })
    meterIds.set(meter.key, pending)
    return pending
  }

  const resolveMeter = async (meter: Meter) => {
    const externalId = meterExternalId(meter.key)

    const existing = await polarRequest(() =>
      sdk.meters.getExternal(externalId),
    ).catch((error) => {
      if (error instanceof errors.ResourceNotFound) return null
      throw error
    })

    if (existing) return existing.id
    const body = {
      external_id: externalId,
      name: meter.name,
      unit: 'custom' as const,
      custom_label: meter.unit,
      filter: {
        conjunction: 'and' as const,
        clauses: [
          { property: 'name', operator: 'eq' as const, value: meter.event },
        ],
      },
      aggregation: meter.aggregation,
    }
    const created = await call(
      'POST',
      '/v1/meters/',
      `${meter.name}: ${meter.aggregation.func} of "${meter.event}"`,
      () => sdk.meters.create(body),
      { body },
    )
    return created.id
  }

  const ensureMeters = async (meters?: Meter[]) => {
    const list = meters ?? (await load()).meters
    const result: { meter: Meter; id: string }[] = []
    for (const meter of list) {
      result.push({ meter, id: await ensureMeter(meter) })
    }
    return result
  }

  const ensureCustomer = async (
    externalId: string,
    email: string,
    name: string,
  ) => {
    try {
      return await polarRequest(() => sdk.customers.getExternal(externalId))
    } catch (error) {
      if (!(error instanceof errors.ResourceNotFound)) throw error
    }
    const body = { external_id: externalId, email, name }
    return call(
      'POST',
      '/v1/customers/',
      `external_id=${externalId}`,
      () => sdk.customers.create(body),
      { body },
    )
  }

  const getQuantities = async (
    externalCustomerId: string,
    start: Date,
    end: Date,
    { log = true }: { log?: boolean } = {},
  ) => {
    const entries = await Promise.all(
      (await ensureMeters()).map(async ({ meter, id }) => {
        const query = {
          start_timestamp: start.toISOString(),
          end_timestamp: end.toISOString(),
          interval: 'day' as const,
          external_customer_id: externalCustomerId,
        }
        const fetch = () => sdk.meters.quantities(id, query)
        const { total } = log
          ? await call(
              'GET',
              `/v1/meters/${meterExternalId(meter.key)}/quantities`,
              `${externalCustomerId}, ${start.toISOString().slice(0, 10)} → ${end.toISOString().slice(0, 10)}`,
              fetch,
              { path: `/v1/meters/${id}/quantities`, query },
            )
          : await polarRequest(fetch)
        return [meter.key, total] as const
      }),
    )
    return Object.fromEntries(entries)
  }

  const meterQuantities = async (
    meter: Meter,
    start: Date,
    end: Date,
    interval: 'hour' | 'day' | 'month',
    externalCustomerId?: string,
  ) => {
    const id = await ensureMeter(meter)
    return polarRequest(() =>
      sdk.meters.quantities(id, {
        start_timestamp: start.toISOString(),
        end_timestamp: end.toISOString(),
        interval,
        external_customer_id: externalCustomerId,
      }),
    )
  }

  const recentMeterEvents = async (meter: Meter) => {
    const id = await ensureMeter(meter)
    const { items } = await polarRequest(() =>
      sdk.events.list({
        meter_id: id,
        sorting: ['-timestamp'],
        limit: 10,
      }),
    )
    return items
  }

  const creditMeter = async (
    externalCustomerId: string,
    meter: Meter,
    units: number,
  ) => {
    await ensureMeter(meter)
    const body = {
      external_customer_id: externalCustomerId,
      external_meter_id: meterExternalId(meter.key),
      units,
    }
    const event = await call(
      'POST',
      '/v1/customer-meters/credits',
      `${units} ${meter.unit} on ${meter.name} for ${externalCustomerId}`,
      () => sdk.customerMeters.credits(body),
      { body },
    )
    // Event listing reads from Tinybird, which gets the event shortly after
    for (const delay of [250, 500, 1000, 1500, 1750]) {
      await new Promise((resolve) => setTimeout(resolve, delay))
      const { items } = await polarRequest(() =>
        sdk.events.list({
          name: 'meter.credited',
          external_customer_id: externalCustomerId,
          start_timestamp: event.timestamp,
          limit: 100,
        }),
      )
      if (items.some(({ id }) => id === event.id)) break
    }
    return event
  }

  // Units credited per meter in [start, end), from Polar's meter.credited events.
  // Reversals are meter.credited events with negative units, so they net out.
  const getCredits = async (
    externalCustomerId: string,
    start: Date,
    end: Date,
  ) => {
    const meters = await ensureMeters()
    const keyById = new Map(meters.map(({ meter, id }) => [id, meter.key]))
    // shortcut: first 100 credit events only, paginate if a period can have more
    const { items } = await polarRequest(() =>
      sdk.events.list({
        name: 'meter.credited',
        external_customer_id: externalCustomerId,
        start_timestamp: start.toISOString(),
        end_timestamp: end.toISOString(),
        limit: 100,
      }),
    )
    const credits: Record<string, number> = Object.fromEntries(
      meters.map(({ meter }) => [meter.key, 0]),
    )
    for (const { metadata } of items) {
      const { meter_id, units } = metadata as {
        meter_id: string
        units: number
      }
      const key = keyById.get(meter_id)
      if (key) credits[key] += units
    }
    return credits
  }

  const preview = async (customer: string, period: Period, now: Date) => {
    const { start, end } = period
    const key = `${customer}:${start.getTime()}:${end.getTime()}`
    const cached = previews.get(key)
    if (end <= now && cached) return cached.usage
    const until = end > now ? now : end
    const usage = await Promise.all([
      getQuantities(customer, start, until, { log: false }),
      getCredits(customer, start, until),
    ])
    if (end <= now) previews.set(key, { usage, expires: Date.now() + 60_000 })
    return usage
  }

  return {
    ...local,
    load,
    ensureCustomer,
    ensureMeters,
    preview,
    getQuantities,
    meterQuantities,
    recentMeterEvents,
    creditMeter,
    getCredits,
  }
}
