import { toast } from '@/components/Toast/use-toast'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { defaultRetry } from './retry'

export type NotificationPreferences =
  schemas['UserOrganizationNotificationPreferences']

const PREFERENCES_PATH =
  '/v1/users/me/organizations/{organization_id}/notification-preferences'

const preferencesKey = (organizationId: string) => [
  'user',
  'organizationNotificationPreferences',
  organizationId,
]

export const useNotificationPreferences = (organizationId: string) =>
  useQuery({
    queryKey: preferencesKey(organizationId),
    queryFn: () =>
      unwrap(
        api.GET(PREFERENCES_PATH, {
          params: { path: { organization_id: organizationId } },
        }),
      ),
    retry: defaultRetry,
  })

export const useUpdateNotificationPreferences = (organizationId: string) => {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (
      body: schemas['UserOrganizationNotificationPreferencesUpdate'],
    ) =>
      unwrap(
        api.PATCH(PREFERENCES_PATH, {
          params: { path: { organization_id: organizationId } },
          body,
        }),
      ),
    onSuccess: (preferences) => {
      queryClient.setQueryData(preferencesKey(organizationId), preferences)
    },
    onError: () => {
      toast({ title: "Couldn't save your notification settings" })
    },
  })
}
