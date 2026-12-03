import { schemas } from '@polar-sh/client'
import { ReadonlyRequestCookies } from 'next/dist/server/web/spec-extension/adapters/request-cookies'

const lastVisitedOrg = 'last_visited_org'
export const POLAR_ENV_COOKIE = 'polar_env'

export type PolarEnv = 'production' | 'sandbox'

export const setLastVisitedOrg = (
  organization: string,
  maxAge: number = 30 * 86400, // Expires in 30 days
) => {
  document.cookie = `${lastVisitedOrg}=${organization}; max-age=${maxAge}; path=/`
}

export const getLastVisitedOrg = (
  cookies: ReadonlyRequestCookies,
  organizations: schemas['Organization'][],
): schemas['Organization'] | undefined => {
  const lastVisitedOrgSlug = cookies.get(lastVisitedOrg)?.value
  if (!lastVisitedOrgSlug) {
    return undefined
  }
  return organizations.find((org) => org.slug === lastVisitedOrgSlug)
}

export const setLastVisitedEnv = (
  env: PolarEnv,
  maxAge: number = 30 * 60, // Expires in 30 minutes
) => {
  const hostname = window.location.hostname
  const domainAttr = hostname.endsWith('.polar.sh') ? '; domain=.polar.sh' : ''
  const secureAttr = window.location.protocol === 'https:' ? '; secure' : ''
  document.cookie = `${POLAR_ENV_COOKIE}=${env}; max-age=${maxAge}; path=/; samesite=lax${domainAttr}${secureAttr}`
}

// Set as onboarding hands over to the dashboard, so the dashboard's first
// render fades in rather than cutting from the launch.
export const ONBOARDING_LAUNCHED_COOKIE = 'polar_onboarding_launched'

export const setOnboardingLaunched = () => {
  document.cookie = `${ONBOARDING_LAUNCHED_COOKIE}=1; max-age=30; path=/; samesite=lax`
}

export const clearOnboardingLaunched = () => {
  document.cookie = `${ONBOARDING_LAUNCHED_COOKIE}=; max-age=0; path=/`
}
