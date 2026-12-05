'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ComponentType, Fragment, useState } from 'react'
import { Pipeline } from '../Pipeline'
import { ChargeFigure } from '../story/ChargeFigure'
import { UnderstandFigure } from '../story/UnderstandFigure'
import { Heading, Section } from './kit'

interface Part {
  id: string
  name: string
  title: string
  subtitle: string
  description: string
  Figure: ComponentType
}

/** The meters in the dashboard: the list, and one meter's usage over the cycle. */
const MetersFigure = () => (
  <Box
    display="block"
    position="relative"
    width="100%"
    aspectRatio="3 / 2"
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
    subtitle: 'the moment your model streams it',
    description:
      'Tokens, agent runs and GPU seconds flow through live meters and land on the invoice, priced however you sell.',
    Figure: MetersFigure,
  },
  {
    id: 'charge',
    name: 'Charge',
    title: 'One invoice for everything',
    subtitle: 'subscriptions, credits and usage together',
    description:
      'Combine a base plan, prepaid credits and metered usage on one product. Polar draws credits down first, bills the overage and settles it at the end of the cycle.',
    Figure: ChargeFigure,
  },
  {
    id: 'understand',
    name: 'Understand',
    title: 'Know your margin',
    subtitle: 'for every customer, not just on average',
    description:
      'Attach the inference cost to the events you already send. Polar collects the revenue, so it can put the two side by side and show the customer burning more than they pay.',
    Figure: UnderstandFigure,
  },
  {
    id: 'sell',
    name: 'Sell',
    title: 'Polar as the merchant of record',
    subtitle: 'the liability lands on our name, not yours',
    description:
      'We act as the reseller of your product in over 100 markets. Payments, sales tax, fraud, refunds and chargebacks are our responsibility, never your paperwork.',
    Figure: Pipeline,
  },
]

/** Static so Tailwind can see them: each part's row in the left column on a desktop. */
const ROW = [
  'lg:row-start-1',
  'lg:row-start-2',
  'lg:row-start-3',
  'lg:row-start-4',
]

/**
 * The parts of the platform as a list on the left that opens one at a time, with the open part's figure on the
 * right. On a phone the figure follows its part in the list.
 */
export const Product = () => {
  const [open, setOpen] = useState(0)
  return (
    <Section id="platform">
      <Heading
        title="From usage to revenue"
        subtitle="Measure, charge, understand, sell"
      />
      <div className="grid grid-cols-1 lg:grid-cols-12 lg:grid-rows-[repeat(4,auto)_1fr] lg:gap-x-8">
        {PARTS.map((part, index) => {
          const active = index === open
          return (
            <Fragment key={part.id}>
              <div
                id={part.id}
                className={`dark:border-polar-700 scroll-mt-28 border-t border-gray-200 lg:col-span-4 lg:col-start-1 ${ROW[index]}`}
              >
                <button
                  type="button"
                  aria-expanded={active}
                  aria-controls={`${part.id}-panel`}
                  onClick={() => setOpen(index)}
                  className="flex w-full cursor-pointer py-6 text-left"
                >
                  <Text
                    variant="heading-xs"
                    as="span"
                    color={active ? 'default' : 'muted'}
                  >
                    {part.name}
                  </Text>
                </button>
                <div
                  id={`${part.id}-panel`}
                  className={`grid transition-[grid-template-rows] duration-300 ease-out ${active ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}
                >
                  <div className="overflow-hidden" inert={!active}>
                    <Box
                      flexDirection="column"
                      alignItems="start"
                      rowGap="l"
                      paddingBottom="2xl"
                    >
                      <Box flexDirection="column">
                        <Text variant="heading-xxs" as="h3">
                          {part.title}
                        </Text>
                        <Text variant="heading-xxs" as="p" color="muted">
                          {part.subtitle}
                        </Text>
                      </Box>
                      <Text variant="body" as="p" color="muted" wrap="pretty">
                        {part.description}
                      </Text>
                    </Box>
                  </div>
                </div>
              </div>
              {active ? (
                <div className="min-w-0 pb-12 lg:col-span-8 lg:col-start-5 lg:row-span-full lg:row-start-1 lg:pb-0">
                  <part.Figure />
                </div>
              ) : null}
            </Fragment>
          )
        })}
      </div>
    </Section>
  )
}
