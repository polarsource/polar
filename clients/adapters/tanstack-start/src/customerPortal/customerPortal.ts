import { createCustomerSessions } from '@polar-sh/sdk/2026-10/services/customer_sessions'
import { createPolarCore, type Environment } from '@polar-sh/sdk/2026-10'
import type { StartRouteHandler } from '../types'

export interface CustomerPortalConfig {
  accessToken: string
  getCustomerId: (req: Request) => Promise<string>
  /** Member opening the portal. A team customer's session needs one. */
  getMemberId?: (req: Request) => Promise<string | undefined>
  getExternalMemberId?: (req: Request) => Promise<string | undefined>
  environment?: Environment
  returnUrl?: string
}

export const CustomerPortal = <TPath extends string = string>({
  accessToken,
  environment,
  getCustomerId,
  getMemberId,
  getExternalMemberId,
  returnUrl,
}: CustomerPortalConfig): StartRouteHandler<TPath> => {
  const polar = createPolarCore({
    accessToken,
    environment,
  })

  return async ({ request }) => {
    const retUrl = returnUrl ? new URL(returnUrl) : undefined

    const customerId = await getCustomerId(request)

    if (!customerId) {
      return Response.json({ error: 'customerId not defined' }, { status: 400 })
    }

    const memberId = await getMemberId?.(request)
    const externalMemberId = await getExternalMemberId?.(request)

    try {
      const result = await createCustomerSessions(polar)({
        customer_id: customerId,
        member_id: memberId || undefined,
        external_member_id: externalMemberId || undefined,
        return_url: retUrl ? decodeURI(retUrl.toString()) : undefined,
      })

      return Response.redirect(result.customer_portal_url)
    } catch (error) {
      console.error(error)
      return Response.json({ error: 'Internal server error' }, { status: 500 })
    }
  }
}
