export const getCustomerPortalPath = (organizationSlug: string | null) => {
  if (!organizationSlug) {
    throw new Error('A hosted customer portal requires an organization slug.')
  }
  return `/${organizationSlug}/portal`
}

export const getCustomerPortalRequestPath = (
  organizationSlug: string | null,
  email: string | null,
  baseSearchParams?: URLSearchParams,
) => {
  const searchParams = new URLSearchParams(baseSearchParams)
  if (email) {
    searchParams.set('email', email)
  }
  return `${getCustomerPortalPath(organizationSlug)}/request?${searchParams}`
}
