'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type {
  BackgroundColorToken,
  TextColorToken,
} from '@polar-sh/orbit/theme'
import * as m from 'motion/react-m'
import type { LucideIcon } from '@polar-sh/orbit/icons'
import type { ReactNode } from 'react'

type Tone = 'success' | 'warning' | 'danger' | 'pending' | 'neutral'

const TONE_APPEARANCE: Record<
  Tone,
  { backgroundColor: BackgroundColorToken; color: TextColorToken }
> = {
  success: { backgroundColor: 'background-success', color: 'text-success' },
  warning: { backgroundColor: 'background-warning', color: 'text-warning' },
  danger: { backgroundColor: 'background-danger', color: 'text-danger' },
  pending: { backgroundColor: 'background-card', color: 'text-disabled' },
  neutral: { backgroundColor: 'background-card', color: 'text-secondary' },
}

interface Props {
  tone?: Tone
  icon?: LucideIcon
  title: string
  description?: ReactNode
  action?: ReactNode
}

export const StatusBlock = ({
  tone = 'neutral',
  icon: Icon,
  title,
  description,
  action,
}: Props) => {
  const appearance = TONE_APPEARANCE[tone]

  return (
    <Box
      flexDirection="column"
      alignItems="center"
      rowGap="m"
      paddingVertical="xl"
      paddingHorizontal="l"
      textAlign="center"
    >
      {Icon && (
        <m.div
          initial={{ opacity: 0, scale: 0.6 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ type: 'spring', stiffness: 400, damping: 22 }}
        >
          <Box
            alignItems="center"
            justifyContent="center"
            width={40}
            height={40}
            borderRadius="full"
            backgroundColor={appearance.backgroundColor}
            color={appearance.color}
          >
            <Icon className="h-5 w-5" />
          </Box>
        </m.div>
      )}
      <Box flexDirection="column" rowGap="xs" alignItems="center">
        <Text fontSize={3} textWrap="pretty">
          {title}
        </Text>
        {description && (
          <Box display="block" maxWidth={420}>
            <Text
              fontSize={1}
              lineHeight="snug"
              color="text-secondary"
              textWrap="balance"
            >
              {description}
            </Text>
          </Box>
        )}
      </Box>
      {action && (
        <Box display="block" marginTop="m">
          {action}
        </Box>
      )}
    </Box>
  )
}
