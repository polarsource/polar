import { StaticImage } from '@/components/Image/StaticImage'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'

// The image beside the flow. While something is launching it grows from the
// right half to the whole window, and what's launching shows over it. As the
// launch ends it fills the window edge to edge and fades to the page, for
// the next page to fade in from.
export const OnboardingPanel = ({
  launch,
  launchEnding = false,
  children,
}: {
  launch?: ReactNode
  launchEnding?: boolean
  // Over the image's corner while nothing is launching.
  children?: ReactNode
}) => {
  const launching = launch !== undefined
  return (
    <div
      className={twMerge(
        'fixed z-30 transition-[top,right,bottom,left] duration-[1100ms] ease-[cubic-bezier(0.76,0,0.24,1)] motion-reduce:transition-none',
        launching
          ? 'inset-0 block max-lg:animate-in max-lg:fade-in lg:inset-4'
          : 'top-4 right-4 bottom-4 left-[calc(50%+1rem)] hidden lg:block',
        launching && launchEnding && 'duration-700 lg:inset-0',
      )}
    >
      <Box
        position="relative"
        width="100%"
        height="100%"
        flexDirection="column"
        justifyContent="end"
        borderRadius={launchEnding ? 'none' : 'l'}
        overflow="hidden"
        padding="2xl"
        backgroundColor={
          launchEnding ? 'background-primary' : 'background-secondary'
        }
        transitionProperty="all"
        transitionDuration="slower"
        ease="standard"
      >
        <StaticImage
          src="/assets/brand/polar_stationery.jpg"
          alt=""
          fill
          priority
          unoptimized
          className={twMerge(
            'animate-in fade-in object-cover transition-opacity duration-500 ease-out',
            // Gone as the panel starts to grow, leaving a plain surface.
            launching && 'opacity-0',
          )}
        />
        {launching ? (
          <Box
            position="absolute"
            top={0}
            right={0}
            bottom={0}
            left={0}
            alignItems="center"
            justifyContent="center"
            opacity={launchEnding ? 0 : 1}
            transitionProperty="opacity"
            transitionDuration="slow"
          >
            {launch}
          </Box>
        ) : (
          children
        )}
      </Box>
    </div>
  )
}
