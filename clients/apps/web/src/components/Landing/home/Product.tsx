'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { Grid, Heading as OrbitHeading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ComponentType, useState } from 'react'
import { Pipeline } from '../Pipeline'
import { ChargeFigure } from '../story/ChargeFigure'
import { UnderstandFigure } from '../story/UnderstandFigure'
import { Heading, Section } from './kit'

interface Part {
  id: string
  name: string
  title: string
  subtitle: string
  Figure: ComponentType
}

/** The meters in the dashboard: the list, and one meter's usage over the cycle. */
const MetersFigure = () => (
  <Box
    display="block"
    position="relative"
    width="100%"
    height="100%"
    minHeight="20rem"
    borderRadius="m"
    overflow="hidden"
  >
    <StaticImage
      src="/assets/landing/product/meters.webp"
      alt="The Polar dashboard on a tilted screen, showing the meters list and the usage chart for a bandwidth meter"
      fill
      sizes="(min-width: 1024px) 66vw, 100vw"
      className="object-cover"
      unoptimized
    />
  </Box>
)

/** The path one event takes through Polar, from the model call to the payout. */
const PARTS: Part[] = [
  {
    id: 'meter',
    name: 'Measure',
    title: 'Every token becomes revenue',
    subtitle: 'the moment your model streams it.',
    Figure: MetersFigure,
  },
  {
    id: 'charge',
    name: 'Charge',
    title: 'One invoice for everything.',
    subtitle: 'Subscriptions, credits and usage together.',
    Figure: ChargeFigure,
  },
  {
    id: 'understand',
    name: 'Understand',
    title: 'Know your margin',
    subtitle: 'for every customer, not just on average.',
    Figure: UnderstandFigure,
  },
  {
    id: 'sell',
    name: 'Sell',
    title: 'Polar is the merchant of record.',
    subtitle: 'The liability lands on our name, not yours.',
    Figure: Pipeline,
  },
]

/**
 * The parts of the platform as a plain list of names on the left, with the chosen part's line set at the foot of
 * the column and its figure on the right.
 */
export const Product = () => {
  const [open, setOpen] = useState(0)
  const part = PARTS[open]
  return (
    <Section id="platform">
      <Heading
        title="From usage to revenue"
        subtitle="Measure, charge, understand, sell"
      />
      <Grid
        templateColumns={{ base: '1fr', lg: '1fr 2fr' }}
        columnGap="2xl"
        rowGap="2xl"
      >
        <Box flexDirection="column" justifyContent="between" rowGap="2xl">
          <Box as="ul" flexDirection="column" alignItems="start" rowGap="xs">
            {PARTS.map((item, index) => (
              <Box as="li" key={item.id} id={item.id}>
                <button
                  type="button"
                  aria-pressed={index === open}
                  onClick={() => setOpen(index)}
                  className="cursor-pointer text-left"
                >
                  <Box
                    as="span"
                    color={{
                      base: index === open ? 'text-primary' : 'text-secondary',
                      hover: 'text-primary',
                    }}
                    transitionProperty="colors"
                    transitionDuration="fast"
                  >
                    <OrbitHeading as="span" size="xs" color="inherit">
                      {item.name}
                    </OrbitHeading>
                  </Box>
                </button>
              </Box>
            ))}
          </Box>
          <Box display="block" maxWidth="20rem" minHeight="5.25rem">
            <OrbitHeading as="span" size="xxs">
              {part.title}{' '}
            </OrbitHeading>
            <OrbitHeading as="span" size="xxs" color="text-secondary">
              {part.subtitle}
            </OrbitHeading>
          </Box>
        </Box>
        {/* Every figure shares one cell and stretches to it, so the section keeps the tallest one's height whichever is showing. */}
        <div className="grid min-w-0">
          {PARTS.map((item, index) => (
            <div
              key={item.id}
              inert={index !== open}
              className={`col-start-1 row-start-1 min-w-0 transition-opacity duration-300 *:flex *:h-full *:flex-col *:justify-center ${index === open ? 'opacity-100' : 'invisible opacity-0'}`}
            >
              <item.Figure />
            </div>
          ))}
        </div>
      </Grid>
    </Section>
  )
}
