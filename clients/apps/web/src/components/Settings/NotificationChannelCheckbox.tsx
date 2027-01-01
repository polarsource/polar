import { schemas } from '@polar-sh/client'
import {
  Checkbox,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

type NotificationChannel = schemas['NotificationChannel']

export const CHANNEL_LABELS: Record<NotificationChannel, string> = {
  inbox: 'Inbox',
  email: 'Email',
  push: 'Push',
}

export const notificationChannels = Object.keys(
  CHANNEL_LABELS,
) as NotificationChannel[]

const toggleChannel = (
  channels: NotificationChannel[],
  channel: NotificationChannel,
  checked: boolean,
) => {
  if (channel === 'inbox') {
    return checked ? [channel] : []
  }
  return notificationChannels.filter((value) =>
    value === channel
      ? checked
      : channels.includes(value) || (checked && value === 'inbox'),
  )
}

export const NotificationChannelCheckbox = ({
  preferences: { label, channels, required_channels },
  channel,
  hasDevice,
  showLabel = false,
  onChannelsChange,
}: {
  preferences: schemas['NotificationTypePreferences']
  channel: NotificationChannel
  hasDevice: boolean
  showLabel?: boolean
  onChannelsChange: (channels: NotificationChannel[]) => void
}) => {
  const name = `${CHANNEL_LABELS[channel]} for ${label}`

  if (required_channels.includes(channel)) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <Box as="span" display="inline-flex" opacity={0.5}>
            <Checkbox
              checked
              aria-disabled
              aria-label={`${name}, required`}
              label={
                showLabel ? `${CHANNEL_LABELS[channel]} · Required` : undefined
              }
            />
          </Box>
        </TooltipTrigger>
        <TooltipContent>Required</TooltipContent>
      </Tooltip>
    )
  }

  return (
    <Checkbox
      checked={channels.includes(channel)}
      disabled={channel === 'push' && !hasDevice}
      aria-label={name}
      label={showLabel ? CHANNEL_LABELS[channel] : undefined}
      onCheckedChange={(checked) =>
        onChannelsChange(toggleChannel(channels, channel, checked === true))
      }
    />
  )
}
