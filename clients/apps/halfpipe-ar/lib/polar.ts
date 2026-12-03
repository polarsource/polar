import { randomUUID } from 'node:crypto'
import { createPolar, errors } from '@polar-sh/sdk/2027-01'
import { meterExternalId, type Meter } from './meters'
import { load, update } from './store'

export const ORGANIZATION_ID =
  process.env.POLAR_ORGANIZATION_ID ?? '18788976-eaf1-459d-a0b5-b453dc4a9dfd'

// The page shows a setup screen instead when the token is missing
const BASE_URL = process.env.POLAR_BASE_URL ?? 'http://127.0.0.1:8000'

const sdk = createPolar({
  accessToken: process.env.POLAR_ACCESS_TOKEN ?? '',
  baseUrl: BASE_URL,
})

type Request = {
  path?: string
  query?: Record<string, string | undefined>
  body?: unknown
}

export const curl = (
  method: string,
  path: string,
  { query, body }: Request,
) => {
  const params = new URLSearchParams(
    Object.entries(query ?? {}).filter(
      (entry): entry is [string, string] => entry[1] !== undefined,
    ),
  ).toString()
  return [
    `curl -X ${method} "${BASE_URL}${path}${params ? `?${params}` : ''}"`,
    `  -H "Authorization: Bearer $POLAR_ACCESS_TOKEN"`,
    ...(body === undefined
      ? []
      : [
          `  -H "Content-Type: application/json"`,
          `  -d '${JSON.stringify(body, null, 2)}'`,
        ]),
  ].join(' \\\n')
}

// Records every Polar call so the demo can show what Halfpipe sends
const call = async <T>(
  method: string,
  path: string,
  detail: string,
  fn: () => Promise<T>,
  request: Request = {},
): Promise<T> => {
  const record = (ok: boolean) =>
    update((state) => {
      state.apiLog.unshift({
        at: new Date().toISOString(),
        method,
        path,
        detail,
        ok,
        curl: curl(method, request.path ?? path, request),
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

// Polar meter ID per Halfpipe meter key, resolved once per process
const meterIds = new Map<string, string>()

const ensureMeter = async (meter: Meter) => {
  const cached = meterIds.get(meter.key)
  if (cached) return cached
  const externalId = meterExternalId(meter.key)

  const existing = await sdk.meters.getExternal(externalId).catch((error) => {
    if (isNotFound(error)) return null
    throw error
  })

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
  const id =
    existing?.id ??
    (
      await call(
        'POST',
        '/v1/meters',
        `${meter.name}: ${meter.aggregation.func} of "${meter.event}"`,
        () => sdk.meters.create(body),
        { body },
      )
    ).id

  meterIds.set(meter.key, id)
  return id
}

// Every Halfpipe meter with its Polar meter ID
export const ensureMeters = async (meters?: Meter[]) => {
  const list = meters ?? (await load()).meters
  const result: { meter: Meter; id: string }[] = []
  for (const meter of list) {
    result.push({ meter, id: await ensureMeter(meter) })
  }
  return result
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
  const body = { external_id: externalId, email, name }
  return call(
    'POST',
    '/v1/customers',
    `external_id=${externalId}`,
    () => sdk.customers.create(body),
    { body },
  )
}

export type UsageEvent = {
  meter: Meter
  timestamp: Date
  // The aggregated property's value, for meters that don't just count
  value?: number
}

export const ingest = async (
  externalCustomerId: string,
  events: UsageEvent[],
) => {
  const counts = events.reduce<Record<string, number>>((acc, { meter }) => {
    acc[meter.event] = (acc[meter.event] ?? 0) + 1
    return acc
  }, {})

  const body = {
    events: events.map(({ meter, timestamp, value }) => ({
      // Halfpipe's own ID, so retried batches are deduplicated
      external_id: randomUUID(),
      name: meter.event,
      external_customer_id: externalCustomerId,
      timestamp: timestamp.toISOString(),
      ...(meter.aggregation.func !== 'count' && value !== undefined
        ? { metadata: { [meter.aggregation.property]: value } }
        : {}),
    })),
  }
  return call(
    'POST',
    '/v1/events/ingest',
    `${Object.entries(counts)
      .map(([name, count]) => `${count}× ${name}`)
      .join(', ')} for ${externalCustomerId}`,
    () => sdk.events.ingest(body),
    { body },
  )
}

export const getQuantities = async (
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
        : await fetch()
      return [meter.key, total] as const
    }),
  )
  return Object.fromEntries(entries)
}

export const meterQuantities = async (
  meter: Meter,
  start: Date,
  end: Date,
  interval: 'hour' | 'day' | 'month',
  externalCustomerId?: string,
) => {
  const id = await ensureMeter(meter)
  return sdk.meters.quantities(id, {
    start_timestamp: start.toISOString(),
    end_timestamp: end.toISOString(),
    interval,
    external_customer_id: externalCustomerId,
  })
}

export const recentMeterEvents = async (meter: Meter) => {
  const id = await ensureMeter(meter)
  const { items } = await sdk.events.list({
    meter_id: id,
    sorting: ['-timestamp'],
    limit: 10,
  })
  return items
}

export const creditMeter = async (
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
  for (let attempt = 0; attempt < 20; attempt++) {
    const { items } = await sdk.events.list({
      name: 'meter.credited',
      external_customer_id: externalCustomerId,
      start_timestamp: event.timestamp,
      limit: 100,
    })
    if (items.some(({ id }) => id === event.id)) break
    await new Promise((resolve) => setTimeout(resolve, 250))
  }
  return event
}

// Units credited per meter in [start, end), from Polar's meter.credited events.
// Reversals are meter.credited events with negative units, so they net out.
export const getCredits = async (
  externalCustomerId: string,
  start: Date,
  end: Date,
) => {
  const meters = await ensureMeters()
  const keyById = new Map(meters.map(({ meter, id }) => [id, meter.key]))
  // shortcut: first 100 credit events only, paginate if a period can have more
  const { items } = await sdk.events.list({
    name: 'meter.credited',
    external_customer_id: externalCustomerId,
    start_timestamp: start.toISOString(),
    end_timestamp: end.toISOString(),
    limit: 100,
  })
  const credits: Record<string, number> = Object.fromEntries(
    meters.map(({ meter }) => [meter.key, 0]),
  )
  for (const { metadata } of items) {
    const { meter_id, units } = metadata as { meter_id: string; units: number }
    const key = keyById.get(meter_id)
    if (key) credits[key] += units
  }
  return credits
}
