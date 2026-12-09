'use client'

import { useOnboardingData } from '@/components/Onboarding/OnboardingContext'
import { OnboardingShell } from '@/components/Onboarding/OnboardingShell'
import { CONFIG } from '@/utils/config'
import { Box } from '@polar-sh/orbit/Box'
import { Text } from '@polar-sh/orbit'
import { ArrowRight, ArrowUpRight } from '@polar-sh/orbit/icons'
import { type ReactNode } from 'react'
import { usePostHog } from '@/hooks/posthog'
import { redirect, useRouter } from 'next/navigation'

export default function Page() {
  const router = useRouter()
  const posthog = usePostHog()
  const { updateData } = useOnboardingData()

  if (CONFIG.IS_SANDBOX) {
    redirect('/onboarding/sandbox')
  }

  const handleSandbox = () => {
    posthog.capture(
      'dashboard:onboarding:mode:click',
      { mode: 'sandbox', source: 'onboarding_start' },
      { send_instantly: true },
    )
    window.location.href = `${CONFIG.SANDBOX_FRONTEND_BASE_URL}/auth?return_to=/onboarding/sandbox&from=onboarding`
  }

  const handleGetStarted = () => {
    posthog.capture('dashboard:onboarding:mode:click', {
      mode: 'production',
      source: 'onboarding_start',
    })
    updateData({
      buildingIntent: ['setting_up_business'],
    })
    router.push('/onboarding/personal')
  }

  return (
    <OnboardingShell
      image="welcome"
      title="Welcome to Polar"
      subtitle="What are you looking to do?"
    >
      {/* The two ways in, as a list to pick from rather than a form. */}
      <Box
        as="ul"
        flexDirection="column"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
      >
        <ModeOption
          title="Set up my business"
          description="Create your organization and start accepting payments."
          icon={<ArrowRight size={18} />}
          onClick={handleGetStarted}
        />
        <ModeOption
          title="Just explore"
          description="Try Polar in a sandbox with test data. No real money."
          icon={<ArrowUpRight size={18} />}
          onClick={handleSandbox}
        />
      </Box>
    </OnboardingShell>
  )
}

const ModeOption = ({
  title,
  description,
  icon,
  onClick,
}: {
  title: string
  description: string
  icon: ReactNode
  onClick: () => void
}) => (
  <Box
    as="li"
    display="block"
    borderBottomWidth={1}
    borderStyle="solid"
    borderColor="border-secondary"
  >
    <button
      type="button"
      onClick={onClick}
      className="w-full cursor-pointer text-left"
    >
      <Box
        alignItems="center"
        justifyContent="between"
        gap="l"
        paddingVertical="xl"
        color={{ base: 'text-tertiary', hover: 'text-primary' }}
        transitionProperty="colors"
        transitionDuration="fast"
      >
        <Box flexDirection="column" rowGap="xs">
          <Text fontWeight="medium">{title}</Text>
          <Text color="text-secondary">{description}</Text>
        </Box>
        {icon}
      </Box>
    </button>
  </Box>
)
