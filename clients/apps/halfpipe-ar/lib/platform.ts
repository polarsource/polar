import { randomUUID } from 'node:crypto'
import {
  createPolar,
  errors,
  type models,
  type Polar,
} from '@polar-sh/sdk/2027-01'
import { workloadIdentity } from '@polar-sh/sdk/auth'
import { polarCLI } from '@polar-sh/sdk/auth/polar-cli'
import { MeteringDeliveryError, type EventInput } from '@polar-sh/sdk/metering'
import { notFound, redirect } from 'next/navigation'
import type { UsageEvent } from './meters'
import { polarRequest } from './rate-limit'
import { store } from './store'

const baseUrl = process.env.POLAR_BASE_URL ?? 'https://sandbox-api.polar.sh'
const platformId = process.env.POLAR_PLATFORM_ID
const accessToken = platformId
  ? workloadIdentity({ platformId, provider: polarCLI() })
  : undefined
export const platform = accessToken
  ? createPolar({ baseUrl, accessToken })
  : null

type Preview = {
  expires: number
  usage: [Record<string, number>, Record<string, number>]
}
const clients = new Map<
  string,
  {
    sdk: Polar
    meterIds: Map<string, Promise<string>>
    previews: Map<string, Preview>
  }
>()

type Request = {
  path?: string
  query?: Record<string, string | undefined>
  body?: unknown
}

const externalPrefix = 'external-'
const isRouteSafe = (id: string) =>
  id !== '.' && id !== '..' && /^[a-zA-Z0-9._~:@-]+$/.test(id)

export function organizationKey({ id, external_id }: models.Organization) {
  return external_id && isRouteSafe(external_id)
    ? `${externalPrefix}${external_id}`
    : id
}

export async function connect(key: string) {
  if (!accessToken || !platform) redirect('/')
  if (typeof key !== 'string') notFound()
  const organization = await polarRequest(() => {
    if (key.startsWith(externalPrefix)) {
      const externalId = key.slice(externalPrefix.length)
      if (!isRouteSafe(externalId)) notFound()
      return platform.organizations.getExternal(externalId)
    }
    if (!/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(key)) notFound()
    return platform.organizations.get(key)
  }).catch((error) => {
    if (error instanceof errors.ResourceNotFound) notFound()
    throw error
  })
  const organizationId = organization.id
  const organizationExternalId = organization.external_id
  const useExternal =
    organizationExternalId && isRouteSafe(organizationExternalId)
  const header = useExternal
    ? `external/${organizationExternalId}`
    : organizationId
  const local = store(organizationId)

  const curl = (method: string, path: string, { query, body }: Request) => {
    const params = new URLSearchParams(
      Object.entries(query ?? {}).filter(
        (entry): entry is [string, string] => entry[1] !== undefined,
      ),
    ).toString()
    return [
      `curl -X ${method} "${baseUrl}${path}${params ? `?${params}` : ''}"`,
      `  -H "Authorization: Bearer $POLAR_ACCESS_TOKEN"`,
      `  -H "Polar-Version: 2027-01"`,
      `  -H "Polar-Organization: ${header}"`,
      ...(body === undefined
        ? []
        : [
            `  -H "Content-Type: application/json"`,
            `  -d '${JSON.stringify(body, null, 2)}'`,
          ]),
    ].join(' \\\n')
  }

  const record = (
    method: string,
    path: string,
    detail: string,
    request: Request,
    ok: boolean,
  ) =>
    local.update((state) => {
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

  const recordEvents = (events: EventInput[], ok: boolean) => {
    const counts = new Map<string, number>()
    for (const event of events) {
      const customer =
        'external_customer_id' in event
          ? event.external_customer_id
          : event.customer_id
      const key = `${event.name} for ${customer}`
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    const detail = Array.from(
      counts,
      ([key, count]) => `${count}× ${key}`,
    ).join(', ')
    return record('POST', '/v1/events/ingest', detail, { body: { events } }, ok)
  }

  let client = clients.get(organizationId)
  if (!client) {
    const sdk = createPolar({
      baseUrl,
      accessToken,
      ...(useExternal ? { organizationExternalId } : { organizationId }),
      onEventAck: (events) => recordEvents(events, true),
    })
    client = { sdk, meterIds: new Map(), previews: new Map() }
    clients.set(organizationId, client)
  }

  const { sdk, previews } = client
  for (const [key, preview] of previews) {
    if (preview.expires <= Date.now()) previews.delete(key)
  }

  const ingest = async (
    mode: 'live' | 'backfill',
    externalCustomerId: string,
    events: UsageEvent[],
  ) => {
    const batch = events.map(({ meter, timestamp, value }) => ({
      external_id: randomUUID(),
      name: meter.event,
      external_customer_id: externalCustomerId,
      timestamp: timestamp.toISOString(),
      ...(meter.aggregation.func !== 'count' && value !== undefined
        ? { metadata: { [meter.aggregation.property]: value } }
        : {}),
    }))
    if (mode === 'live') {
      for (const event of batch) await sdk.track(event)
      try {
        await sdk.flush({ timeoutMs: 90_000 })
      } catch (error) {
        if (error instanceof MeteringDeliveryError)
          await recordEvents(error.events, false)
        throw error
      }
      return
    }

    try {
      await polarRequest(() => sdk.events.ingest({ events: batch }))
      previews.clear()
    } catch (error) {
      await recordEvents(batch, false)
      throw error
    }
    await recordEvents(batch, true)
  }

  const call = async <T>(
    method: string,
    path: string,
    detail: string,
    fn: () => Promise<T>,
    request: Request = {},
  ): Promise<T> => {
    try {
      const result = await polarRequest(fn)
      await record(method, path, detail, request, true)
      return result
    } catch (error) {
      await record(method, path, detail, request, false)
      throw error
    }
  }

  return {
    organization: {
      key: organizationKey(organization),
      name: organization.name ?? organization.external_id ?? organization.id,
    },
    ...client,
    ingest,
    ...local,
    reset: async () => {
      previews.clear()
      client.meterIds.clear()
      await local.reset()
    },
    curl,
    call,
  }
}
