'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { ReactNode } from 'react'

export const STEP_REVEAL_CLASS_NAME =
  'animate-in fade-in slide-in-from-bottom-1 motion-reduce:slide-in-from-bottom-0 duration-200 ease-[cubic-bezier(0,0,0,1)]'

export type FederationPolicyStepState = 'done' | 'current' | 'upcoming'

const StepNumber = ({
  number,
  state,
}: {
  number: number
  state: FederationPolicyStepState
}) => (
  <Box
    width={24}
    height={24}
    flexShrink={0}
    alignItems="center"
    justifyContent="center"
    borderRadius="full"
    borderWidth={1}
    borderStyle="solid"
    borderColor={state === 'upcoming' ? 'border-primary' : 'border-secondary'}
    backgroundColor={
      state === 'upcoming' ? 'background-primary' : 'background-inverse'
    }
    transitionProperty="common"
    transitionDuration="base"
    ease="decelerate"
  >
    {state === 'done' ? (
      <Text as="span" color="inverse">
        <Check
          size={13}
          strokeWidth={2.5}
          aria-hidden="true"
          className="animate-in fade-in zoom-in-90 motion-reduce:zoom-in-100 duration-200 ease-[cubic-bezier(0,0,0,1)]"
        />
      </Text>
    ) : (
      <Text
        as="span"
        variant="caption"
        color={state === 'current' ? 'inverse' : 'muted'}
      >
        {number}
      </Text>
    )}
  </Box>
)

export const FederationPolicyStep = ({
  number,
  title,
  question,
  hint,
  summary,
  state,
  last = false,
  onChange,
  children,
}: {
  number: number
  title: string
  question: string
  hint: string
  summary: ReactNode
  state: FederationPolicyStepState
  last?: boolean
  onChange?: () => void
  children: ReactNode
}) => (
  <Box
    as="li"
    display="grid"
    gridTemplateColumns="24px minmax(0, 1fr)"
    columnGap="l"
    aria-current={state === 'current' ? 'step' : undefined}
  >
    <Box flexDirection="column" alignItems="center">
      <StepNumber number={number} state={state} />
      {!last && (
        <Box
          width={2}
          flexGrow={1}
          minHeight={16}
          borderRadius="full"
          backgroundColor={
            state === 'done' ? 'background-inverse' : 'background-card'
          }
          transitionProperty="colors"
          transitionDuration="base"
          ease="decelerate"
        />
      )}
    </Box>
    <Box
      flexDirection="column"
      minWidth={0}
      paddingBottom={last ? 'none' : 'xl'}
    >
      <Box alignItems="start" justifyContent="between" gap="m" minHeight={24}>
        <Box flexDirection="column" gap="xs" minWidth={0}>
          {/* Fixed to the number's height so the title centres on it at any text size. */}
          <Box height={24} alignItems="center">
            <Text
              variant={state === 'current' ? 'heading-xxs' : 'title'}
              color={state === 'upcoming' ? 'muted' : 'default'}
            >
              {state === 'current' ? question : title}
            </Text>
          </Box>
          {state !== 'current' && (
            <Text variant="caption" color="muted" truncate>
              {state === 'done' ? summary || hint : hint}
            </Text>
          )}
        </Box>
        {state === 'done' && onChange && (
          <Box height={24} alignItems="center">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="-mr-3"
              onClick={onChange}
            >
              Change
            </Button>
          </Box>
        )}
      </Box>
      {state === 'current' && (
        <Box marginTop="l" flexDirection="column">
          <div className={STEP_REVEAL_CLASS_NAME}>{children}</div>
        </Box>
      )}
    </Box>
  </Box>
)

export const FederationPolicyStepAction = ({
  children,
  loading,
}: {
  children: ReactNode
  loading?: boolean
}) => (
  <Box
    justifyContent="end"
    marginTop="s"
    paddingTop="l"
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-secondary"
  >
    <Button type="submit" loading={loading}>
      {children}
    </Button>
  </Box>
)
