import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { Client, schemas, unwrap } from '@polar-sh/client'
import { notFound, redirect } from 'next/navigation'
import { cache } from 'react'

/**
 * Check if an authenticated user has billing permissions.
 *
 * Billing permissions are required for:
 * - Cancelling/updating subscriptions
 * - Managing payment methods
 * - Viewing orders/invoices
 *
 * @param authenticatedUser - The authenticated portal user (customer or member)
 * @returns true if the user has billing permissions
 */
export const hasBillingPermission = (
  authenticatedUser: schemas['PortalAuthenticatedUser'] | undefined,
): boolean => {
  // Unauthenticated users can't access billing
  if (!authenticatedUser) {
    return false
  }
  // Customers always have billing access (legacy behavior)
  if (authenticatedUser.type === 'customer') {
    return true
  }
  // Members need owner or billing_manager role
  return (
    authenticatedUser.role === 'owner' ||
    authenticatedUser.role === 'billing_manager'
  )
}

// Same portal page, under the current slug
export const getPortalPathForCurrentSlug = (
  requestPath: string | null,
  oldSlug: string,
  currentSlug: string,
): string => {
  const oldPath = getCustomerPortalPath(oldSlug)
  const currentPath = getCustomerPortalPath(currentSlug)
  return requestPath?.startsWith(oldPath)
    ? `${currentPath}${requestPath.slice(oldPath.length)}`
    : currentPath
}

const _getOrganizationOrNotFound = async (
  api: Client,
  slug: string,
  searchParams?: Record<string, string>,
): Promise<schemas['CustomerOrganizationData']> => {
  return unwrap(
    api.GET('/v1/customer-portal/organizations/{slug}', {
      params: {
        path: {
          slug,
        },
      },
      next: {
        revalidate: 600,
        tags: [`organizations:${slug}`],
      },
    }),
    {
      404: notFound,
      429: () => redirect(`/too-many-requests`),
      401: () =>
        redirect(
          `${getCustomerPortalPath(slug)}/request?${new URLSearchParams(searchParams)}`,
        ),
    },
  )
}

// Tell React to memoize it for the duration of the request
export const getOrganizationOrNotFound = cache(_getOrganizationOrNotFound)

/**
 * Where to send the customer after they sign in: `returnTo` if it's a page of
 * this organization's portal, the portal home otherwise.
 */
export const getPortalSignInRedirect = (
  organizationSlug: string | null,
  returnTo: string | null | undefined,
): string => {
  const portalPath = `${getCustomerPortalPath(organizationSlug)}/`
  if (!returnTo?.startsWith(portalPath)) {
    return portalPath
  }
  const { pathname } = new URL(returnTo, 'https://polar.sh')
  return pathname.startsWith(portalPath) ? returnTo : portalPath
}

/**
 * The sign-in page for a portal page, with `return_to` set so the customer
 * comes back to `path` after signing in.
 */
export const getPortalSignInURL = (
  organizationSlug: string | null,
  path: string,
  searchParams: Record<string, string> = {},
): string => {
  const query = new URLSearchParams(searchParams)
  const returnTo = `${getCustomerPortalPath(organizationSlug)}/${path}${query.size ? `?${query}` : ''}`
  query.set('return_to', returnTo)
  return `${getCustomerPortalPath(organizationSlug)}/request?${query}`
}
