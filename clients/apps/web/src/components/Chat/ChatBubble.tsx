import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import * as m from 'motion/react-m'
import React, { useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { MessageAttachments } from './MessageAttachments'
import { exactTime, relativeTime } from './time'
import { type ChatAttachment, type ChatMessage } from './types'

const EMPTY_ATTACHMENTS: ChatAttachment[] = []

export const BUBBLE_SPRING = {
  type: 'spring',
  stiffness: 300,
  damping: 23,
  mass: 1,
} as const

export const ROW_FADE = { duration: 0.25, ease: 'easeOut' } as const

interface Props {
  message: ChatMessage
  attachments?: ChatAttachment[]
  avatar?: React.ReactNode
  animate: boolean
  isFirstInGroup: boolean
  isLastInGroup: boolean
}

export const ChatBubble = ({
  message,
  attachments = EMPTY_ATTACHMENTS,
  avatar,
  animate,
  isFirstInGroup,
  isLastInGroup,
}: Props) => {
  const [showEntrance] = useState(animate)

  const isSelf = message.sender === 'self'

  return (
    <m.div
      initial={showEntrance ? { opacity: 0 } : false}
      animate={{ opacity: 1 }}
      transition={ROW_FADE}
    >
      <Box
        flexDirection="column"
        alignItems={isSelf ? 'end' : 'start'}
        rowGap="xs"
        marginTop={isFirstInGroup ? 's' : 'none'}
      >
        <div
          className={`flex w-full items-end gap-2 ${
            isSelf ? 'flex-row-reverse' : ''
          }`}
        >
          {isLastInGroup ? avatar : <div className="w-7 shrink-0" />}
          <m.div
            className="max-w-[80%]"
            initial={showEntrance ? { scale: 0.8, y: 10 } : false}
            animate={{ scale: 1, y: 0 }}
            transition={BUBBLE_SPRING}
            style={{
              transformOrigin: isSelf ? 'bottom right' : 'bottom left',
            }}
          >
            <div
              className={twMerge(
                'flex flex-col gap-2 p-3 whitespace-pre-wrap',
                isSelf
                  ? twMerge(
                      'dark:bg-polar-100 rounded-l-2xl bg-neutral-800',
                      isFirstInGroup ? 'rounded-tr-2xl' : 'rounded-tr-lg',
                      !isLastInGroup && 'rounded-br-lg',
                    )
                  : twMerge(
                      'dark:bg-polar-600 rounded-r-2xl bg-gray-100',
                      isFirstInGroup ? 'rounded-tl-2xl' : 'rounded-tl-lg',
                      !isLastInGroup && 'rounded-bl-lg',
                    ),
              )}
            >
              {message.body && (
                <Text color={isSelf ? 'text-inverse' : 'text-primary'}>
                  {message.body}
                </Text>
              )}
              <MessageAttachments attachments={attachments} inverse={isSelf} />
            </div>
          </m.div>
        </div>
        {isLastInGroup && (
          <div
            className={isSelf ? 'mr-9' : 'ml-9'}
            title={exactTime(message.createdAt)}
          >
            <Text fontSize={1} lineHeight="snug" color="text-secondary">
              {relativeTime(message.createdAt)}
            </Text>
          </div>
        )}
      </Box>
    </m.div>
  )
}
