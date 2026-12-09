import { createCustomerSessions } from '@polar-sh/sdk/2026-10/services/customer_sessions'
import { createPolarCore, type Environment } from '@polar-sh/sdk/2026-10'
import { type NextRequest, NextResponse } from 'next/server'

interface CustomerPortalBaseConfig {
  accessToken: string
  environment?: Environment
  returnUrl?: string
  /** Member opening the portal. A team customer's session needs one. */
  getMemberId?: (req: NextRequest) => Promise<string | undefined>
  getExternalMemberId?: (req: NextRequest) => Promise<string | undefined>
}

interface CustomerPortalCustomerIdConfig extends CustomerPortalBaseConfig {
  getCustomerId: (req: NextRequest) => Promise<string>
  getExternalCustomerId?: never
}

interface CustomerPortalExternalCustomerIdConfig extends CustomerPortalBaseConfig {
  getCustomerId?: never
  getExternalCustomerId: (req: NextRequest) => Promise<string>
}

function configIsExternalCustomerIdConfig(
  config: CustomerPortalConfig,
): config is CustomerPortalExternalCustomerIdConfig {
  return typeof config.getExternalCustomerId === 'function'
}

export type CustomerPortalConfig =
  | CustomerPortalCustomerIdConfig
  | CustomerPortalExternalCustomerIdConfig

export const CustomerPortal = (config: CustomerPortalConfig) => {
  const { accessToken, environment, returnUrl } = config

  const polar = createPolarCore({
    accessToken,
    environment,
  })

  const resolveMember = async (req: NextRequest) => ({
    member_id: (await config.getMemberId?.(req)) || undefined,
    external_member_id: (await config.getExternalMemberId?.(req)) || undefined,
  })

  return async (req: NextRequest) => {
    const decodedReturnUrl = returnUrl
      ? decodeURI(new URL(returnUrl).toString())
      : undefined

    if (configIsExternalCustomerIdConfig(config)) {
      const externalCustomerId = await config.getExternalCustomerId(req)

      if (!externalCustomerId) {
        return NextResponse.json(
          { error: 'externalCustomerId not defined' },
          { status: 400 },
        )
      }

      const member = await resolveMember(req)

      try {
        const { customer_portal_url } = await createCustomerSessions(polar)({
          return_url: decodedReturnUrl,
          external_customer_id: externalCustomerId,
          ...member,
        })

        return NextResponse.redirect(customer_portal_url)
      } catch (error) {
        console.error(error)
        return NextResponse.error()
      }
    }

    const customerId = await config.getCustomerId(req)

    if (!customerId) {
      return NextResponse.json(
        { error: 'customerId not defined' },
        { status: 400 },
      )
    }

    const member = await resolveMember(req)

    try {
      const { customer_portal_url } = await createCustomerSessions(polar)({
        return_url: decodedReturnUrl,
        customer_id: customerId,
        ...member,
      })

      return NextResponse.redirect(customer_portal_url)
    } catch (error) {
      console.error(error)
      return NextResponse.error()
    }
  }
}
