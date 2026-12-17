import { createPolar, errors } from '@polar-sh/sdk/2027-01'
import { workloadIdentity } from '@polar-sh/sdk/auth'
import { polarCLI } from '@polar-sh/sdk/auth/polar-cli'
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
  const sdk = createPolar({ baseUrl, accessToken, organizationId })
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

  // Records every Polar call so the demo can show what Halfpipe sends
  const call = async <T>(
    method: string,
    path: string,
    detail: string,
    fn: () => Promise<T>,
    request: Request = {},
  ): Promise<T> => {
    const record = (ok: boolean) =>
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

    try {
      const result = await fn()
      await record(true)
      return result
    } catch (error) {
      await record(false)
      throw error
    }
  }

  return {
    organization: {
      id: organization.id,
      name: organization.name ?? organization.external_id ?? organization.id,
    },
    sdk,
    ...local,
    curl,
    call,
  }
}
