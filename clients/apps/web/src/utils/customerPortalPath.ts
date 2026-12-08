export const getCustomerPortalPath = (organizationSlug: string) => {
  if (!organizationSlug) {
    throw new Error('A hosted customer portal requires an organization slug.')
  }
  return `/${organizationSlug}/portal`
}
