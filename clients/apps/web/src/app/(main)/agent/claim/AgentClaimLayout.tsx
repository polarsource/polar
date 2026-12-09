'use client'

import { OnboardingLayout } from '@/components/Layout/OnboardingLayout'
import { PolarLogotype } from '@/components/Layout/Public/PolarLogotype'
import { useAuth } from '@/hooks/auth'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode } from 'react'

export const CLAIM_STEPS = [
  {
    id: 'account',
    title: 'Create an account',
    description: 'To continue the setup',
  },
  {
    id: 'claim',
    title: 'Claim',
    description: 'Take ownership of what your agent set up.',
  },
] as const

const AgentClaimLayout = ({
  currentStepIndex,
  title,
  subtitle,
  actions,
  children,
}: {
  currentStepIndex: number
  title: string
  subtitle?: ReactNode
  actions?: ReactNode
  children?: ReactNode
}) => {
  const { currentUser } = useAuth()

  return (
    <OnboardingLayout
      image="claim"
      branding={
        <Box color="text-primary">
          <PolarLogotype
            logoVariant="logotype"
            logoClassName="ml-0"
            size={84}
          />
        </Box>
      }
      steps={CLAIM_STEPS}
      currentStepIndex={currentStepIndex}
      footer={
        currentUser && (
          <Box flexDirection="column">
            <Text fontSize={1} lineHeight="snug" color="text-secondary">
              Signed in as
            </Text>
            <Text fontSize={1} lineHeight="snug" fontWeight="medium">
              {currentUser.email}
            </Text>
          </Box>
        )
      }
      title={title}
      subtitle={subtitle}
      actions={actions}
    >
      {children}
    </OnboardingLayout>
  )
}

export default AgentClaimLayout
