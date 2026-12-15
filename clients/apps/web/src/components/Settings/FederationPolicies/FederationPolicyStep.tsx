'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { ReactNode } from 'react'

export type FederationPolicyStepState = 'done' | 'current' | 'upcoming'

const StepMarker = ({ state }: { state: FederationPolicyStepState }) =>
  state === 'done' ? (
    <Text as="span" color="muted">
      <Check size={14} aria-hidden="true" />
    </Text>
  ) : (
    <Box
      width={state === 'current' ? 10 : 8}
      height={state === 'current' ? 10 : 8}
      borderRadius="full"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor={state === 'current' ? 'background-inverse' : undefined}
    />
  )

export const FederationPolicyStep = ({
  title,
  question,
  hint,
  summary,
  state,
  last = false,
  onChange,
  children,
}: {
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
    gridTemplateColumns="20px minmax(0, 1fr)"
    columnGap="l"
    aria-current={state === 'current' ? 'step' : undefined}
  >
    <Box flexDirection="column" alignItems="center">
      <Box height={20} alignItems="center" justifyContent="center">
        <StepMarker state={state} />
      </Box>
      {!last && (
        <Box
          flexGrow={1}
          marginVertical="xs"
          borderLeftWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
        />
      )}
    </Box>
    <Box
      flexDirection="column"
      minWidth={0}
      paddingBottom={last ? 'none' : 'xl'}
    >
      <Box alignItems="start" justifyContent="between" gap="m">
        <Box flexDirection="column" gap="xs" minWidth={0}>
          <Text
            variant="title"
            color={state === 'upcoming' ? 'muted' : 'default'}
          >
            {state === 'current' ? question : title}
          </Text>
          {state !== 'current' && (
            <Text variant="caption" color="muted" truncate>
              {state === 'done' ? summary || hint : hint}
            </Text>
          )}
        </Box>
        {state === 'done' && onChange && (
          <Button type="button" size="sm" variant="ghost" onClick={onChange}>
            Change
          </Button>
        )}
      </Box>
      {state === 'current' && (
        <Box marginTop="l" flexDirection="column">
          <div className="animate-in fade-in slide-in-from-bottom-1 motion-reduce:slide-in-from-bottom-0 duration-200 ease-out">
            {children}
          </div>
        </Box>
      )}
    </Box>
  </Box>
)
