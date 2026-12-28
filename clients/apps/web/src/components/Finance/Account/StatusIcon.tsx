'use client'

import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import type {
  BackgroundColorToken,
  TextColorToken,
} from '@polar-sh/orbit/theme'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import {
  Check as CheckIcon,
  CircleDashed as CircleDashedIcon,
  Clock as ClockIcon,
  type LucideIcon,
  Minus as MinusIcon,
  X as XIcon,
} from '@polar-sh/orbit/icons'
const WAITING_REASONS: ReadonlySet<schemas['OrganizationReviewCheckReason']> =
  new Set(['external_pending', 'not_authorized'])

const STATUS_ICONS: Record<
  schemas['OrganizationReviewCheckStatus'],
  LucideIcon
> = {
  passed: CheckIcon,
  failed: XIcon,
  warning: MinusIcon,
  pending: CircleDashedIcon,
}

type ReviewCheckStatusAppearance = {
  backgroundColor: BackgroundColorToken
  color: TextColorToken
}

const STATUS_APPEARANCE: Record<
  schemas['OrganizationReviewCheckStatus'],
  ReviewCheckStatusAppearance
> = {
  passed: { backgroundColor: 'background-success', color: 'text-success' },
  failed: { backgroundColor: 'background-danger', color: 'text-danger' },
  warning: { backgroundColor: 'background-warning', color: 'text-warning' },
  pending: { backgroundColor: 'background-secondary', color: 'text-disabled' },
}

interface Props {
  status: schemas['OrganizationReviewCheckStatus']
  reasons?: schemas['OrganizationReviewCheckReason'][] | null
  icon?: 'waiting' | 'dashed'
}

export const StatusIcon = ({ status, reasons, icon }: Props) => {
  const isWaiting =
    icon === 'waiting' ||
    (status === 'pending' &&
      (reasons ?? []).some((reason) => WAITING_REASONS.has(reason)))
  const Icon = isWaiting
    ? ClockIcon
    : icon === 'dashed'
      ? CircleDashedIcon
      : STATUS_ICONS[status]
  const appearance = STATUS_APPEARANCE[status]

  return (
    <Box
      alignItems="center"
      justifyContent="center"
      width={24}
      height={24}
      flexShrink={0}
      borderRadius="full"
      backgroundColor={appearance.backgroundColor}
      color={appearance.color}
    >
      <AnimatePresence mode="popLayout" initial={false}>
        <m.span
          key={`${status}-${isWaiting}-${icon}`}
          initial={{ opacity: 0, scale: 0.5 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.5 }}
          transition={{ type: 'spring', stiffness: 500, damping: 24 }}
          className="flex items-center justify-center"
        >
          <Icon className="h-3.5 w-3.5" />
        </m.span>
      </AnimatePresence>
    </Box>
  )
}
