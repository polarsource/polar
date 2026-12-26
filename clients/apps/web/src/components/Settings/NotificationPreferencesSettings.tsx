'use client'

import { useListNotificationRecipients } from '@/hooks/queries/notificationRecipients'
import {
  useNotificationPreferences,
  useUpdateNotificationPreferences,
  type NotificationPreferences,
} from '@/hooks/queries/user_organizations'
import { useOptimisticSave } from '@/hooks/useOptimisticSave'
import { schemas } from '@polar-sh/client'
import { Alert, Switch, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useIsMobile } from '@polar-sh/ui/hooks/use-mobile'
import { useId, useRef } from 'react'
import {
  NotificationPreferencesCards,
  NotificationPreferencesTable,
  type NotificationPreferencesMatrixProps,
} from './NotificationPreferencesMatrix'

const sameChannels = (a: string[], b: string[] | undefined) =>
  a.length === b?.length && a.every((channel) => b.includes(channel))

const changesSince = (
  saved: NotificationPreferences,
  { types, exclude_free_products }: NotificationPreferences,
): schemas['UserOrganizationNotificationPreferencesUpdate'] => {
  const changed = types.filter(
    ({ type, channels }) =>
      !sameChannels(
        channels,
        saved.types.find((other) => other.type === type)?.channels,
      ),
  )
  return {
    ...(changed.length > 0 && {
      types: Object.fromEntries(
        changed.map(({ type, channels }) => [type, channels]),
      ),
    }),
    ...(exclude_free_products !== saved.exclude_free_products && {
      exclude_free_products,
    }),
  }
}

const groupByCategory = (types: NotificationPreferences['types']) => {
  const groups: NotificationPreferencesMatrixProps['groups'] = []
  for (const preferences of types) {
    const group = groups.find(([category]) => category === preferences.category)
    if (group) {
      group[1].push(preferences)
    } else {
      groups.push([preferences.category, [preferences]])
    }
  }
  return groups
}

const NotificationPreferencesForm = ({
  organizationId,
  preferences,
  hasDevice,
}: {
  organizationId: string
  preferences: NotificationPreferences
  hasDevice: boolean
}) => {
  const save = useUpdateNotificationPreferences(organizationId)
  const saved = useRef(preferences)
  const { value, update } = useOptimisticSave(preferences, async (next) => {
    await save.mutateAsync(changesSince(saved.current, next))
    saved.current = next
    return true
  })
  const isMobile = useIsMobile()
  const Matrix = isMobile
    ? NotificationPreferencesCards
    : NotificationPreferencesTable
  const titleId = useId()
  const descriptionId = useId()

  return (
    <Matrix
      groups={groupByCategory(value.types)}
      hasDevice={hasDevice}
      onChannelsChange={(type, channels) =>
        update((previous) => ({
          ...previous,
          types: previous.types.map((other) =>
            other.type === type ? { ...other, channels } : other,
          ),
        }))
      }
      excludeFreeProducts={
        <Box alignItems="center" columnGap="m">
          <Switch
            checked={value.exclude_free_products}
            aria-labelledby={titleId}
            aria-describedby={descriptionId}
            onCheckedChange={(exclude_free_products) =>
              update((previous) => ({ ...previous, exclude_free_products }))
            }
          />
          <Box flexDirection="column" rowGap="xs">
            <Text id={titleId} weight="medium">
              Exclude free products
            </Text>
            <Text id={descriptionId} variant="caption" color="muted">
              Skip sales notifications for free products.
            </Text>
          </Box>
        </Box>
      }
    />
  )
}

export const NotificationPreferencesSettings = ({
  organization,
}: {
  organization: Pick<schemas['Organization'], 'id'>
}) => {
  const preferences = useNotificationPreferences(organization.id)
  const recipients = useListNotificationRecipients()

  if (preferences.isLoadingError) {
    return (
      <Alert
        variant="danger"
        title="Couldn't load your notification settings"
      />
    )
  }
  if (!preferences.data || recipients.isLoading) {
    return null
  }

  return (
    <NotificationPreferencesForm
      organizationId={organization.id}
      preferences={preferences.data}
      hasDevice={recipients.isError || !!recipients.data?.items.length}
    />
  )
}
