import { createPolar, errors, type Polar } from '@polar-sh/sdk/2027-01'
import { workloadIdentity } from '@polar-sh/sdk/auth'
import { polarCLI } from '@polar-sh/sdk/auth/polar-cli'
import type { EventInput } from '@polar-sh/sdk/metering'
import { notFound, redirect } from 'next/navigation'
import { store } from './store'

const baseUrl = process.env.POLAR_BASE_URL ?? 'https://sandbox-api.polar.sh'
const platformId = process.env.POLAR_PLATFORM_ID
const accessToken = platformId
  ? workloadIdentity({ platformId, provider: polarCLI() })
  : undefined
export const platform = accessToken
  ? createPolar({ baseUrl, accessToken })
  : null

const clients = new Map<string, Polar>()

type Request = {
  path?: string
  query?: Record<string, string | undefined>
  body?: unknown
}

export async function connect(organizationId: string) {
  if (!accessToken || !platform) redirect('/')
  if (
    typeof organizationId !== 'string' ||
    !/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(organizationId)
  ) {
    notFound()
  }
  const organization = await platform.organizations
    .get(organizationId)
    .catch((error) => {
      if (error instanceof errors.ResourceNotFound) notFound()
      throw error
    })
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
      `  -H "Polar-Organization: ${organizationId}"`,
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

  let sdk = clients.get(organizationId)
  if (!sdk) {
    sdk = createPolar({
      baseUrl,
      accessToken,
      organizationId,
      onEventAck: (events) => recordEvents(events, true),
    })
    clients.set(organizationId, sdk)
  }

  const call = async <T>(
    method: string,
    path: string,
    detail: string,
    fn: () => Promise<T>,
    request: Request = {},
  ): Promise<T> => {
    try {
      const result = await fn()
      await record(method, path, detail, request, true)
      return result
    } catch (error) {
      await record(method, path, detail, request, false)
      throw error
    }
  }

  return {
    organization: {
      id: organization.id,
      name: organization.name ?? organization.external_id ?? organization.id,
    },
    sdk,
    recordEvents,
    ...local,
    curl,
    call,
  }
}
