import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode, Ref } from 'react'
import { OnboardingPanel, type OnboardingImage } from './OnboardingPanel'
import { OnboardingStepper, type OnboardingStep } from './OnboardingStepper'

const EMPTY_STEPS: readonly OnboardingStep<never>[] = []

interface OnboardingLayoutProps<StepId extends string> {
  // The image beside the flow, one of the set rendered for these pages.
  image: OnboardingImage
  branding: ReactNode
  introduction?: ReactNode
  footer?: ReactNode
  mobileFooter?: ReactNode
  steps?: readonly OnboardingStep<StepId>[]
  currentStepIndex?: number
  onStepSelect?: (step: StepId) => void
  stepDescriptions?: Partial<Record<StepId, ReactNode>>
  title?: string
  subtitle?: ReactNode
  actions?: ReactNode
  actionsContainerRef?: Ref<HTMLElement>
  // Set while the flow launches what it built: the image takes the window
  // and shows it.
  launch?: ReactNode
  // The launch is over: the panel takes the window for the next page.
  launchEnding?: boolean
  children?: ReactNode
}

// The flow on the left, and a Polar image on the right with the steps over it.
export function OnboardingLayout<StepId extends string>({
  image,
  branding,
  introduction,
  footer,
  mobileFooter,
  steps = EMPTY_STEPS,
  currentStepIndex = -1,
  onStepSelect,
  stepDescriptions,
  title,
  subtitle,
  actions,
  actionsContainerRef,
  launch,
  launchEnding,
  children,
}: OnboardingLayoutProps<StepId>) {
  return (
    <Box
      display={{ base: 'flex', lg: 'grid' }}
      flexDirection="column"
      gridTemplateColumns={{ lg: 'minmax(0, 1fr) minmax(0, 1fr)' }}
      minHeight="100dvh"
      // Grows with a long flow rather than shrinking to the window inside a
      // flex parent.
      flexShrink={0}
      backgroundColor="background-primary"
    >
      {/* The logo at the top, the footer at the bottom and the flow between
        them, in the middle when it's short. All three share one column and
        one edge, and scroll with the page when the flow is long. */}
      <Box flexDirection="column" minHeight="100dvh">
        <Box justifyContent="center" paddingHorizontal="l" flexShrink={0}>
          <Box
            width="100%"
            maxWidth="28rem"
            minHeight={40}
            alignItems="center"
            paddingTop={{ base: 'xl', lg: '3xl' }}
            paddingBottom={{ lg: 'l' }}
          >
            {branding}
          </Box>
        </Box>

        <Box
          flex={1}
          flexDirection="column"
          // Positioned, so what's absolutely placed inside (like the hidden
          // inputs behind checkboxes) stays with it rather than stretching
          // the page.
          position="relative"
          paddingHorizontal="l"
        >
          <Box
            as="main"
            width="100%"
            maxWidth="28rem"
            marginHorizontal="auto"
            marginVertical={{ lg: 'auto' }}
            flexDirection="column"
            rowGap="2xl"
            paddingTop={{ base: 'xl', lg: '2xl' }}
            paddingBottom={{ base: '5xl', lg: '2xl' }}
          >
            {steps.length > 0 && (
              <Box
                display={{ base: 'flex', lg: 'none' }}
                width="100%"
                alignItems="center"
                gap="s"
              >
                {steps.map((flowStep, index) => (
                  <Box key={flowStep.id} flex={1}>
                    <Box
                      display="block"
                      height={2}
                      width="100%"
                      borderRadius="full"
                      backgroundColor={
                        index <= currentStepIndex
                          ? 'background-inverse'
                          : 'background-card'
                      }
                    />
                  </Box>
                ))}
              </Box>
            )}

            {introduction}

            {(title || subtitle) && (
              <Box flexDirection="column" rowGap="m">
                {title && <Heading level={6}>{title}</Heading>}
                {subtitle && (
                  <Text fontSize={3} textWrap="pretty" color="text-secondary">
                    {subtitle}
                  </Text>
                )}
              </Box>
            )}

            {children}

            {(actions || actionsContainerRef) && (
              // A bar along the bottom of a phone's screen, under the form
              // otherwise.
              <Box
                width="100%"
                position={{ base: 'fixed', lg: 'static' }}
                bottom={0}
                left={0}
                right={0}
                zIndex={10}
                borderTopWidth={{ base: 1, lg: 0 }}
                borderStyle="solid"
                borderColor="border-secondary"
                backgroundColor={{ base: 'background-primary' }}
                padding={{ base: 'l', lg: 'none' }}
              >
                <Box
                  ref={actionsContainerRef}
                  width="100%"
                  justifyContent="end"
                >
                  {actions}
                </Box>
              </Box>
            )}

            {mobileFooter}
          </Box>
        </Box>

        {footer && (
          <Box
            display={{ base: 'none', lg: 'flex' }}
            justifyContent="center"
            paddingHorizontal="l"
            flexShrink={0}
          >
            <Box
              width="100%"
              maxWidth="28rem"
              minHeight={40}
              alignItems="center"
              paddingTop="l"
              paddingBottom="3xl"
            >
              {footer}
            </Box>
          </Box>
        )}
      </Box>

      {/* Holds the right half; the panel itself is fixed so it can grow. */}
      <Box as="aside" display={{ base: 'none', lg: 'block' }} />
      <OnboardingPanel
        image={image}
        launch={launch}
        launchEnding={launchEnding}
      >
        {steps.length > 0 && (
          <Box
            position="relative"
            alignSelf="start"
            maxWidth="24rem"
            backgroundColor="background-primary"
            borderRadius="l"
            padding="xl"
          >
            <OnboardingStepper
              steps={steps}
              currentStepIndex={currentStepIndex}
              onStepSelect={onStepSelect}
              stepDescriptions={stepDescriptions}
            />
          </Box>
        )}
      </OnboardingPanel>
    </Box>
  )
}
