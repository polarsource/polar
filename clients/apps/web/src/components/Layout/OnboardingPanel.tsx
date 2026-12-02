'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { Box } from '@polar-sh/orbit/Box'
import {
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react'
import { twMerge } from 'tailwind-merge'

// How long the image and what's over it take to fade before the panel grows.
const CLEAR_MS = 450
// How long the panel takes to grow to the window.
const GROW_MS = 1100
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
// fills the window edge to edge in the page's colour, holding the launch's
// last word until the next page arrives to fade in from it.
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

  useEffect(() => {
    if (!launching) return
    // On a phone there's no panel to grow: it shows the launch once faded in.
    const grow = setTimeout(
      () => setPhase(wide ? 'growing' : 'grown'),
      CLEAR_MS,
    )
    const grown = setTimeout(() => setPhase('grown'), CLEAR_MS + GROW_MS)
    return () => {
      clearTimeout(grow)
      clearTimeout(grown)
    }
  }, [launching, wide])

  const covering = phase === 'growing' || phase === 'grown'
  return (
    <div
      className={twMerge(
        'fixed top-0 right-0 bottom-0 z-30 transition-[left,padding,opacity] duration-[1100ms] ease-[cubic-bezier(0.76,0,0.24,1)] motion-reduce:transition-none',
        launching ? 'block' : 'hidden lg:block',
        covering || !wide ? 'left-0' : 'left-1/2',
        launchEnding || !wide ? 'p-0' : 'p-4',
        // On a phone it's hidden until it launches, and fades in once.
        !wide && (!launching || phase === 'clearing')
          ? 'opacity-0'
          : 'opacity-100',
        launchEnding && 'duration-700',
      )}
    >
      <div
        className={twMerge(
          'relative h-full w-full overflow-hidden rounded-2xl transition-[border-radius] duration-700',
          launchEnding && 'rounded-none',
        )}
      >
        <Box
          position="absolute"
          top={0}
          right={0}
          bottom={0}
          left={0}
          backgroundColor="background-secondary"
        />
        <Box
          position="absolute"
          top={0}
          right={0}
          bottom={0}
          left={0}
          opacity={launching ? 0 : 1}
          transitionProperty="opacity"
          transitionDuration="slower"
          ease="decelerate"
        >
          <StaticImage
            src={`/assets/onboarding/polar_onboarding_${image}.jpg`}
            alt=""
            fill
            priority
            unoptimized
            className="animate-in fade-in object-cover duration-1000 ease-out"
          />
        </Box>
        {/* The page's own colour, under the launch as it ends: the dashboard
          fades in from it. */}
        <Box
          position="absolute"
          top={0}
          right={0}
          bottom={0}
          left={0}
          backgroundColor="background-primary"
          opacity={launchEnding ? 1 : 0}
          transitionProperty="opacity"
          transitionDuration="slower"
          ease="standard"
        />
        {phase === 'grown' ? (
          <Box
            position="absolute"
            top={0}
            right={0}
            bottom={0}
            left={0}
            alignItems="center"
            justifyContent="center"
          >
            {launch}
          </Box>
        ) : (
          <Box
            position="absolute"
            top={0}
            right={0}
            bottom={0}
            left={0}
            flexDirection="column"
            justifyContent="end"
            padding="2xl"
            opacity={launching ? 0 : 1}
            transitionProperty="opacity"
            transitionDuration="slower"
            ease="accelerate"
          >
            {children}
          </Box>
        )}
      </div>
    </div>
  )
}
