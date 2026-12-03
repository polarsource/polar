import { randomUUID } from 'node:crypto'
import { createPolar, errors } from '@polar-sh/sdk/2027-01'
import { METERS, meterExternalId, type MeterKey } from './meters'
import { update } from './store'

export const ORGANIZATION_ID =
  process.env.POLAR_ORGANIZATION_ID ?? '18788976-eaf1-459d-a0b5-b453dc4a9dfd'

// The page shows a setup screen instead when the token is missing
const sdk = createPolar({
  accessToken: process.env.POLAR_ACCESS_TOKEN ?? '',
  baseUrl: process.env.POLAR_BASE_URL ?? 'http://127.0.0.1:8000',
})

// Records every Polar call so the demo can show what Halfpipe sends
const call = async <T>(
  method: string,
  path: string,
  detail: string,
  fn: () => Promise<T>,
): Promise<T> => {
  const record = (ok: boolean) =>
    update((state) => {
      state.apiLog.unshift({
        at: new Date().toISOString(),
        method,
        path,
        detail,
        ok,
      })
      state.apiLog.length = Math.min(state.apiLog.length, 50)
    })

  try {
    const result = await fn()
    await record(true)
    return result
  } catch (error) {
    await record(false)
    throw error
  }
}

const isNotFound = (error: unknown) => error instanceof errors.ResourceNotFound

export const getOrganization = () =>
  sdk.organizations.get(ORGANIZATION_ID).catch(() => null)

// Polar meter ID per Halfpipe meter, resolved once per process
const meterIds = new Map<MeterKey, string>()

export const ensureMeters = async () => {
  for (const key of Object.keys(METERS) as MeterKey[]) {
    if (meterIds.has(key)) continue
    const externalId = meterExternalId(key)
    const meter = METERS[key]

    const existing = await sdk.meters.getExternal(externalId).catch((error) => {
      if (isNotFound(error)) return null
      throw error
    })

    const id =
      existing?.id ??
      (
        await call(
          'POST',
          '/v1/meters',
          `${meter.name}: ${meter.aggregation.func} of "${meter.event}"`,
          () =>
            sdk.meters.create({
              external_id: externalId,
              name: meter.name,
              unit: 'custom',
              custom_label: meter.unit,
              filter: {
                conjunction: 'and',
                clauses: [
                  { property: 'name', operator: 'eq', value: meter.event },
                ],
              },
              aggregation: meter.aggregation,
            }),
        )
      ).id

    meterIds.set(key, id)
  }
  return meterIds
}

export const ensureCustomer = async (
  externalId: string,
  email: string,
  name: string,
) => {
  try {
    return await sdk.customers.getExternal(externalId)
  } catch (error) {
    if (!isNotFound(error)) throw error
  }
  return call('POST', '/v1/customers', `external_id=${externalId}`, () =>
    sdk.customers.create({ external_id: externalId, email, name }),
  )
}

export type UsageEvent = {
  meter: MeterKey
  timestamp: Date
  minutes?: number
}

export const ingest = async (
  externalCustomerId: string,
  events: UsageEvent[],
) => {
  const counts = events.reduce<Record<string, number>>((acc, { meter }) => {
    acc[METERS[meter].event] = (acc[METERS[meter].event] ?? 0) + 1
    return acc
  }, {})

  return call(
    'POST',
    '/v1/events/ingest',
    `${Object.entries(counts)
      .map(([name, count]) => `${count}× ${name}`)
      .join(', ')} for ${externalCustomerId}`,
    () =>
      sdk.events.ingest({
        events: events.map(({ meter, timestamp, minutes }) => ({
          // Halfpipe's own ID, so retried batches are deduplicated
          external_id: randomUUID(),
          name: METERS[meter].event,
          external_customer_id: externalCustomerId,
          timestamp: timestamp.toISOString(),
          ...(minutes !== undefined ? { metadata: { minutes } } : {}),
        })),
      }),
  )
}

export const getQuantities = async (
  externalCustomerId: string,
  start: Date,
  end: Date,
  { log = true }: { log?: boolean } = {},
) => {
  const ids = await ensureMeters()
  const entries = await Promise.all(
    [...ids].map(async ([key, id]) => {
      const fetch = () =>
        sdk.meters.quantities(id, {
          start_timestamp: start.toISOString(),
          end_timestamp: end.toISOString(),
          interval: 'day',
          external_customer_id: externalCustomerId,
        })
      const { total } = log
        ? await call(
            'GET',
            `/v1/meters/${meterExternalId(key)}/quantities`,
            `${externalCustomerId}, ${start.toISOString().slice(0, 10)} → ${end.toISOString().slice(0, 10)}`,
            fetch,
          )
        : await fetch()
      return [key, total] as const
    }),
  )
  return Object.fromEntries(entries) as Record<MeterKey, number>
}

export const meterQuantities = async (
  key: MeterKey,
  start: Date,
  end: Date,
  interval: 'hour' | 'day' | 'month',
  externalCustomerId?: string,
) => {
  const id = (await ensureMeters()).get(key)!
  return sdk.meters.quantities(id, {
    start_timestamp: start.toISOString(),
    end_timestamp: end.toISOString(),
    interval,
    external_customer_id: externalCustomerId,
  })
}

export const recentMeterEvents = async (key: MeterKey) => {
  const id = (await ensureMeters()).get(key)!
  const { items } = await sdk.events.list({
    meter_id: id,
    sorting: ['-timestamp'],
    limit: 10,
  })
  return items
}

export const creditMeter = async (
  externalCustomerId: string,
  key: MeterKey,
  units: number,
) => {
  await ensureMeters()
  return call(
    'POST',
    '/v1/customer-meters/credits',
    `${units} ${METERS[key].unit} on ${METERS[key].name} for ${externalCustomerId}`,
    () =>
      sdk.customerMeters.credits({
        external_customer_id: externalCustomerId,
        external_meter_id: meterExternalId(key),
        units,
      }),
  )
}

// Units credited per meter in [start, end), from Polar's meter.credited events.
// Reversals are meter.credited events with negative units, so they net out.
export const getCredits = async (
  externalCustomerId: string,
  start: Date,
  end: Date,
) => {
  const ids = await ensureMeters()
  const keyById = new Map([...ids].map(([key, id]) => [id, key]))
  // shortcut: first 100 credit events only, paginate if a period can have more
  const { items } = await sdk.events.list({
    name: 'meter.credited',
    external_customer_id: externalCustomerId,
    start_timestamp: start.toISOString(),
    end_timestamp: end.toISOString(),
    limit: 100,
  })
  const credits = Object.fromEntries(
    [...ids.keys()].map((key) => [key, 0]),
  ) as Record<MeterKey, number>
  for (const { metadata } of items) {
    const { meter_id, units } = metadata as { meter_id: string; units: number }
    const key = keyById.get(meter_id)
    if (key) credits[key] += units
  }
  return credits
}
