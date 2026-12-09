import { StaticImage } from '@/components/Image/StaticImage'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import type { ReactNode } from 'react'

interface PlateProps {
  title: string
  desc: string
  image: { src: string; alt: string; focus?: string }
  /** Drawn over the image, which is dimmed to carry it. */
  overlay?: ReactNode
  /** Where "Learn more" leads; left out, the plate has no link. */
  href?: string
}

/** A tall image tile with its title and a line or two under it: the landing's card for a row of three. */
export const Plate = ({ title, desc, image, overlay, href }: PlateProps) => (
  <Box flexDirection="column" rowGap="xl">
    <div className="relative flex aspect-4/5 items-center justify-center overflow-hidden rounded-lg px-8 py-10">
      <StaticImage
        src={image.src}
        alt={image.alt}
        fill
        sizes="(min-width: 1280px) 33vw, (min-width: 768px) 50vw, 100vw"
        unoptimized
        className="object-cover"
        style={{ objectPosition: image.focus ?? 'center' }}
      />
      {overlay ? (
        <>
          <div className="pointer-events-none absolute inset-0 bg-black/40" />
          <Box
            position="relative"
            width="100%"
            alignItems="center"
            justifyContent="center"
          >
            {overlay}
          </Box>
        </>
      ) : null}
    </div>
    <Box flexDirection="column" rowGap="xs">
      <Heading level={3} size="xxs">
        {title}
      </Heading>
      <Text fontSize={3} color="text-secondary" as="p" textWrap="pretty">
        {desc}
      </Text>
      {href ? (
        <a href={href}>
          <Box
            alignItems="center"
            columnGap="xs"
            paddingTop="s"
            color={{ base: 'text-primary', hover: 'text-secondary' }}
            transitionProperty="colors"
            transitionDuration="fast"
          >
            <Text fontSize={3} textWrap="pretty" color="inherit">
              Learn more
            </Text>
            <ArrowRight size={16} />
          </Box>
        </a>
      ) : null}
    </Box>
  </Box>
)
