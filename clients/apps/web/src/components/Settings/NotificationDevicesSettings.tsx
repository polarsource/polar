'use client'

import { formatDate } from '@/components/Events/timestampFormat'
import {
  useDeleteNotificationRecipient,
  useListNotificationRecipients,
} from '@/hooks/queries/notificationRecipients'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text } from '@polar-sh/orbit'
import {
  SettingsGroup,
  SettingsGroupItem,
  SettingsGroupRow,
} from './SettingsGroup'

const PLATFORM_LABELS: Record<
  schemas['NotificationRecipientPlatform'],
  string
> = {
  ios: 'iOS',
  android: 'Android',
}

export const NotificationDevicesSettings = () => {
  const { data: recipients, isLoadingError } = useListNotificationRecipients()
  const remove = useDeleteNotificationRecipient()

  if (isLoadingError) {
    return <Alert variant="danger" title="Couldn't load your devices" />
  }
  if (!recipients) {
    return null
  }

  return (
    <SettingsGroup>
      {recipients.items.map(({ id, platform, created_at, expo_push_token }) => {
        const registered = `Registered ${formatDate(new Date(created_at))}`
        return (
          <SettingsGroupItem
            key={id}
            layout="inline"
            title={PLATFORM_LABELS[platform]}
            description={`${registered} · token ending in ${expo_push_token.slice(-5, -1)}`}
          >
            <Button
              variant="secondary"
              size="sm"
              aria-label={`Remove ${PLATFORM_LABELS[platform]} device. ${registered}`}
              loading={remove.isPending && remove.variables === id}
              disabled={remove.isPending}
              onClick={() => remove.mutate(id)}
            >
              Remove
            </Button>
          </SettingsGroupItem>
        )
      })}
      {recipients.items.length === 0 && (
        <SettingsGroupRow>
          <Text color="muted">
            No device registered. Install the Polar app and sign in to receive
            push notifications.
          </Text>
        </SettingsGroupRow>
      )}
    </SettingsGroup>
  )
}
