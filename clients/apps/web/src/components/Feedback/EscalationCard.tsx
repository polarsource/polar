'use client'

import { useAuth } from '@/hooks/auth'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { Button } from '@polar-sh/orbit'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@polar-sh/orbit'
import { TextArea } from '@polar-sh/orbit'
import { useState } from 'react'

import { MAX_MESSAGE_LENGTH } from './constants'

interface EscalationCardProps {
  initialType: schemas['FeedbackType']
  onSubmit: (note: string, type: schemas['FeedbackType']) => void
  onCancel: () => void
  isSubmitting: boolean
  hasError: boolean
}

const TYPE_OPTIONS: { value: schemas['FeedbackType']; label: string }[] = [
  { value: 'question', label: 'Question' },
  { value: 'feedback', label: 'Feedback' },
  { value: 'bug', label: 'Bug' },
]

export const EscalationCard = ({
  initialType,
  onSubmit,
  onCancel,
  isSubmitting,
  hasError,
}: EscalationCardProps) => {
  const [type, setType] = useState<schemas['FeedbackType']>(initialType)
  const [note, setNote] = useState('')
  const { currentUser } = useAuth()

  return (
    <Box
      flexDirection="column"
      rowGap="m"
      padding="l"
      borderRadius="l"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box flexDirection="column" rowGap="xs">
        <h3 className="text-sm font-medium">Send to the Polar team</h3>
        <p className="dark:text-polar-500 text-sm text-gray-500">
          The full transcript is included automatically. Add anything else
          you&apos;d like to share below.
          {currentUser?.email && (
            <>
              {' '}
              Our reply will be sent by email to{' '}
              <span className="font-medium">{currentUser.email}</span>.
            </>
          )}
        </p>
      </Box>
      <Box flexDirection="column" rowGap="xs">
        <TextArea
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Anything else you want to add?"
          rows={4}
          maxLength={MAX_MESSAGE_LENGTH}
          disabled={isSubmitting}
        />
        <span className="dark:text-polar-400 self-end text-sm text-gray-400">
          {note.length} / {MAX_MESSAGE_LENGTH}
        </span>
      </Box>
      {hasError && (
        <Box
          display="block"
          borderRadius="l"
          backgroundColor="background-warning"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-warning"
          padding="l"
          color="text-warning"
        >
          <p className="text-sm">
            We could not send your message. Try again or close this window.
          </p>
        </Box>
      )}
      <Box alignItems="center" justifyContent="between" columnGap="s">
        <Select
          value={type}
          onValueChange={(value) => setType(value as schemas['FeedbackType'])}
          disabled={isSubmitting}
        >
          <SelectTrigger className="w-auto">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {TYPE_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Box columnGap="s">
          <Button
            type="button"
            variant="ghost"
            onClick={onCancel}
            disabled={isSubmitting}
          >
            Close
          </Button>
          <Button
            type="button"
            onClick={() => onSubmit(note, type)}
            loading={isSubmitting}
            disabled={isSubmitting}
          >
            Send
          </Button>
        </Box>
      </Box>
    </Box>
  )
}
