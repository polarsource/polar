import { CATEGORY_LABELS } from '@/components/Notifications/filterOptions'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode } from 'react'
import {
  CHANNEL_LABELS,
  NotificationChannelCheckbox,
  notificationChannels,
} from './NotificationChannelCheckbox'
import { SettingsGroup, SettingsGroupRow } from './SettingsGroup'

type TypePreferences = schemas['NotificationTypePreferences']

export interface NotificationPreferencesMatrixProps {
  groups: [schemas['NotificationCategory'], TypePreferences[]][]
  hasDevice: boolean
  excludeFreeProducts: ReactNode
  onChannelsChange: (
    type: TypePreferences['type'],
    channels: schemas['NotificationChannel'][],
  ) => void
}

const NO_DEVICE =
  'Push is off until you register a device. Install the Polar app and sign in.'

const Cell = ({
  children,
  centered = false,
  divided = true,
}: {
  children: ReactNode
  centered?: boolean
  divided?: boolean
}) => (
  <Box
    flexDirection="column"
    alignItems={centered ? 'center' : 'start'}
    rowGap="xs"
    minWidth={centered ? 72 : undefined}
    paddingHorizontal="l"
    paddingVertical="m"
    borderTopWidth={divided ? 1 : 0}
    borderStyle="solid"
    borderColor="border-primary"
    textAlign="left"
  >
    {children}
  </Box>
)

export const NotificationPreferencesTable = ({
  groups,
  hasDevice,
  excludeFreeProducts,
  onChannelsChange,
}: NotificationPreferencesMatrixProps) => (
  <Box
    display="block"
    overflow="hidden"
    borderRadius="l"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    {/* Box renders no table element: these classes only lay the table out. */}
    <table className="w-full">
      <thead>
        <tr>
          <th scope="col">
            <Cell divided={false}>
              <Text variant="caption" color="muted" weight="medium">
                Notification
              </Text>
            </Cell>
          </th>
          {notificationChannels.map((channel) => (
            <th key={channel} scope="col">
              <Cell centered divided={false}>
                <Text
                  variant="caption"
                  weight="medium"
                  color={
                    channel === 'push' && !hasDevice ? 'disabled' : 'muted'
                  }
                >
                  {CHANNEL_LABELS[channel]}
                </Text>
              </Cell>
            </th>
          ))}
        </tr>
      </thead>
      {groups.map(([category, types]) => (
        <tbody key={category} className="align-top">
          <tr>
            <th scope="rowgroup" colSpan={notificationChannels.length + 1}>
              <Box
                paddingHorizontal="l"
                paddingVertical="s"
                borderTopWidth={1}
                borderStyle="solid"
                borderColor="border-primary"
                backgroundColor="background-secondary"
              >
                <Text variant="caption" color="muted" weight="medium">
                  {CATEGORY_LABELS[category]}
                </Text>
              </Box>
            </th>
          </tr>
          {types.map((preferences) => (
            <tr key={preferences.type}>
              <th scope="row">
                <Cell>
                  <Text weight="medium">{preferences.label}</Text>
                  <Text variant="caption" color="muted" weight="regular">
                    {preferences.description}
                  </Text>
                </Cell>
              </th>
              {notificationChannels.map((channel) => (
                <td key={channel}>
                  <Cell centered>
                    <NotificationChannelCheckbox
                      preferences={preferences}
                      channel={channel}
                      hasDevice={hasDevice}
                      onChannelsChange={(channels) =>
                        onChannelsChange(preferences.type, channels)
                      }
                    />
                  </Cell>
                </td>
              ))}
            </tr>
          ))}
          {category === 'sales' && (
            <tr>
              <td colSpan={notificationChannels.length + 1}>
                <Cell>{excludeFreeProducts}</Cell>
              </td>
            </tr>
          )}
        </tbody>
      ))}
      {!hasDevice && (
        <tfoot>
          <tr>
            <td colSpan={notificationChannels.length + 1}>
              <Cell>
                <Text variant="caption" color="muted">
                  {NO_DEVICE}
                </Text>
              </Cell>
            </td>
          </tr>
        </tfoot>
      )}
    </table>
  </Box>
)

export const NotificationPreferencesCards = ({
  groups,
  hasDevice,
  excludeFreeProducts,
  onChannelsChange,
}: NotificationPreferencesMatrixProps) => (
  <Box flexDirection="column" rowGap="l">
    {groups.map(([category, types]) => (
      <SettingsGroup key={category} title={CATEGORY_LABELS[category]}>
        {types.map((preferences) => (
          <SettingsGroupRow key={preferences.type}>
            <Box flexDirection="column" rowGap="m">
              <Box flexDirection="column" rowGap="xs">
                <Text weight="medium">{preferences.label}</Text>
                <Text variant="caption" color="muted">
                  {preferences.description}
                </Text>
              </Box>
              <Box flexWrap="wrap" columnGap="l" rowGap="s">
                {notificationChannels.map((channel) => (
                  <NotificationChannelCheckbox
                    key={channel}
                    preferences={preferences}
                    channel={channel}
                    hasDevice={hasDevice}
                    showLabel
                    onChannelsChange={(channels) =>
                      onChannelsChange(preferences.type, channels)
                    }
                  />
                ))}
              </Box>
            </Box>
          </SettingsGroupRow>
        ))}
        {category === 'sales' && (
          <SettingsGroupRow>{excludeFreeProducts}</SettingsGroupRow>
        )}
      </SettingsGroup>
    ))}
    {!hasDevice && (
      <Text variant="caption" color="muted">
        {NO_DEVICE}
      </Text>
    )}
  </Box>
)
