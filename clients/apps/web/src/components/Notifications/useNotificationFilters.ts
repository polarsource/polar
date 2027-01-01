import { useAuth } from '@/hooks/auth'
import { inboxStatusValues } from '@/hooks/queries/notifications'
import { isDashboardOrganization } from '@/utils/organizationIdentity'
import type { schemas } from '@polar-sh/client'
import { parseAsString, parseAsStringLiteral, useQueryStates } from 'nuqs'
import { notificationCategories } from './filterOptions'

export const ALL_ORGANIZATIONS = 'all'

const filterParsers = {
  status: parseAsStringLiteral(inboxStatusValues).withDefault('all'),
  organization_id: parseAsString,
  category: parseAsStringLiteral(notificationCategories),
}

export const useNotificationFilters = (
  currentOrganization: schemas['Organization'],
) => {
  const { userOrganizations } = useAuth()
  const organizations = userOrganizations.filter(isDashboardOrganization)
  const [{ status, organization_id, category }, setFilters] =
    useQueryStates(filterParsers)

  const hasSeveralOrganizations = organizations.length > 1
  const organization =
    hasSeveralOrganizations && organization_id === ALL_ORGANIZATIONS
      ? undefined
      : (organizations.find(({ id }) => id === organization_id) ??
        currentOrganization)

  return {
    filters: {
      status,
      organizationId: organization?.id,
      category: category ?? undefined,
    },
    organization,
    organizations,
    hasSeveralOrganizations,
    setStatus: (value: typeof status) => setFilters({ status: value }),
    setOrganizationId: (value: string) =>
      setFilters({
        organization_id: value === currentOrganization.id ? null : value,
      }),
    setCategory: (value: typeof category) => setFilters({ category: value }),
  }
}
