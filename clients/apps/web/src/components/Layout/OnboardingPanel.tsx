'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { Box } from '@polar-sh/orbit/Box'
import { m } from 'motion/react'
import { useState, useSyncExternalStore, type ReactNode } from 'react'

const EASE_IN_OUT = [0.76, 0, 0.24, 1] as const
const EASE_OUT = [0, 0, 0, 1] as const
// The panel sits beside the flow from Orbit's `lg` breakpoint up.
const WIDE_QUERY = '(min-width: 1024px)'

const subscribeToWidth = (onChange: () => void) => {
  const query = window.matchMedia(WIDE_QUERY)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

const useIsWide = () =>
  useSyncExternalStore(
    subscribeToWidth,
    () => window.matchMedia(WIDE_QUERY).matches,
    () => true,
  )

// The rendered image for each page of a flow, one per page.
export type OnboardingImage =
  | 'welcome'
  | 'personal'
  | 'business'
  | 'product'
  | 'sandbox'
  | 'claim'
  | 'authorize'
  | 'token'

// Where a launch is at: what was on the panel fading away, the empty panel
// growing to the window, then the launch itself.
type Phase = 'idle' | 'clearing' | 'growing' | 'grown'

// The image beside the flow. When something launches, the image and what's
// over it fade away, the empty panel grows from the right half to the
// window, and only then does the launch show. As the launch ends the panel
// fills the window edge to edge and fades to the page, for the next page to
// fade in from.
export const OnboardingPanel = ({
  image,
  launch,
  launchEnding = false,
  children,
}: {
  image: OnboardingImage
  launch?: ReactNode
  launchEnding?: boolean
  // Over the image's corner while nothing is launching.
  children?: ReactNode
}) => {
  const launching = launch !== undefined
  const wide = useIsWide()
  const [phase, setPhase] = useState<Phase>('idle')
  if (launching && phase === 'idle') setPhase('clearing')
  if (!launching && phase !== 'idle') setPhase('idle')

  const covering = phase === 'growing' || phase === 'grown'
  // Fades the image and what's over it, at rest and on the way out.
  const contentTransition = launching
    ? { duration: 0.45, ease: EASE_OUT }
    : { duration: 1, ease: EASE_OUT }

  return (
    <m.div
      className={launching ? 'fixed z-30 block' : 'fixed z-30 hidden lg:block'}
      style={{ top: 0, right: 0, bottom: 0 }}
      initial={false}
      animate={{
        left: covering || !wide ? '0%' : '50%',
        padding: launchEnding || !wide ? 0 : 16,
        // On a phone there's no panel to grow: it fades in over the flow.
        opacity: !wide && phase === 'clearing' ? 0 : 1,
      }}
      transition={{ duration: launchEnding ? 0.7 : 1.1, ease: EASE_IN_OUT }}
      onAnimationComplete={() => {
        if (phase === 'growing') setPhase('grown')
      }}
    >
      <m.div
        className="relative h-full w-full overflow-hidden"
        initial={false}
        animate={{ borderRadius: launchEnding ? 0 : 16 }}
        transition={{ duration: 0.7, ease: EASE_IN_OUT }}
      >
        <Box
          position="absolute"
          top={0}
          right={0}
          bottom={0}
          left={0}
          backgroundColor="background-secondary"
        />
        <m.div
          className="absolute inset-0"
          initial={{ opacity: 0 }}
          animate={{ opacity: launching ? 0 : 1 }}
          transition={contentTransition}
          onAnimationComplete={() => {
            if (phase === 'clearing') setPhase(wide ? 'growing' : 'grown')
          }}
        >
          <StaticImage
            src={`/assets/onboarding/polar_onboarding_${image}.jpg`}
            alt=""
            fill
            priority
            unoptimized
            className="object-cover"
          />
        </m.div>
        {phase === 'grown' ? (
          <m.div
            className="absolute inset-0 flex items-center justify-center"
            initial={{ opacity: 1 }}
            animate={{ opacity: launchEnding ? 0 : 1 }}
            transition={{ duration: 0.32, ease: EASE_OUT }}
          >
            {launch}
          </m.div>
        ) : (
          <m.div
            className="absolute inset-0 flex flex-col justify-end p-8"
            initial={false}
            animate={{ opacity: launching ? 0 : 1 }}
            transition={contentTransition}
          >
            {children}
          </m.div>
        )}
        {/* The page's own colour, over everything as the launch ends. */}
        <m.div
          className="pointer-events-none absolute inset-0"
          initial={false}
          animate={{ opacity: launchEnding ? 1 : 0 }}
          transition={{ duration: 0.7, ease: EASE_IN_OUT }}
        >
          <Box
            width="100%"
            height="100%"
            backgroundColor="background-primary"
          />
        </m.div>
      </m.div>
    </m.div>
  )
}
