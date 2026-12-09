'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  CircleAlert as AlertCircleIcon,
  TriangleAlert as AlertTriangleIcon,
} from '@polar-sh/orbit/icons'
import type { ComponentType, ReactNode } from 'react'

type Tone = 'danger' | 'warning'

interface PathCardBannerProps {
  tone: Tone
  title: string
  description?: ReactNode
}

const ICONS: Record<Tone, ComponentType<{ className?: string }>> = {
  danger: AlertCircleIcon,
  warning: AlertTriangleIcon,
}

export const PathCardBanner = ({
  tone,
  title,
  description,
}: PathCardBannerProps) => {
  const Icon = ICONS[tone]
  const iconColor = tone === 'danger' ? 'text-danger' : 'text-warning'

  return (
    <Box flexDirection="column" rowGap="xs">
      <Box alignItems="center" columnGap="xs">
        <Box color={iconColor} display="inline-flex">
          <Icon className="h-3.5 w-3.5" />
        </Box>
        <Text
          fontSize={1}
          lineHeight="snug"
          fontWeight="medium"
          color={iconColor}
        >
          {title}
        </Text>
      </Box>
      {description && (
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          {description}
        </Text>
      )}
    </Box>
  )
}
