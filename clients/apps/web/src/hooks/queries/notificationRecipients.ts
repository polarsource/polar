import { toast } from '@/components/Toast/use-toast'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { defaultRetry } from './retry'

const RECIPIENTS_KEY = ['notification_recipients']

export const useListNotificationRecipients = () =>
  useQuery({
    queryKey: RECIPIENTS_KEY,
    queryFn: () => unwrap(api.GET('/v1/notifications/recipients')),
    retry: defaultRetry,
  })

export const useDeleteNotificationRecipient = () => {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (id: string) => {
      const { error } = await api.DELETE('/v1/notifications/recipients/{id}', {
        params: { path: { id } },
      })
      if (error) {
        throw error
      }
    },
    onSuccess: (_, id) => {
      queryClient.setQueryData<
        schemas['ListResource_NotificationRecipientSchema_']
      >(
        RECIPIENTS_KEY,
        (recipients) =>
          recipients && {
            ...recipients,
            items: recipients.items.filter((recipient) => recipient.id !== id),
          },
      )
    },
    onError: () => {
      toast({ title: "Couldn't remove the device" })
    },
  })
}
