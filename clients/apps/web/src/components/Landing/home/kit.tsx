import { Text, Heading as OrbitHeading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import type { PropsWithChildren, ReactNode } from 'react'

/**
 * A landing section: generous air above and below, and a hairline above it when `divided`. The air is larger than
 * the spacing scale's top step, so it is set with a class on a plain wrapper.
 */
export const Section = ({
  id,
  divided = false,
  close = false,
  children,
}: PropsWithChildren<{
  id?: string
  divided?: boolean
  /** Less air above, for the section that follows straight on from the hero. */
  close?: boolean
}>) => (
  <Box
    as="section"
    id={id}
    display="block"
    width="100%"
    borderTopWidth={divided ? 1 : 0}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <div className={close ? 'pt-14 pb-20 md:pt-28 md:pb-36' : 'py-20 md:py-36'}>
      <Box flexDirection="column" rowGap={{ base: '3xl', md: '4xl' }}>
        {children}
      </Box>
    </div>
  </Box>
)

/** The same section on a tinted band that runs out to both edges of the screen. */
export const Band = ({ id, children }: PropsWithChildren<{ id?: string }>) => (
  <div className="dark:bg-polar-900 mx-[calc(50%-50vw)] bg-gray-50 px-[calc(50vw-50%)]">
    <Section id={id}>{children}</Section>
  </div>
)

interface HeadingProps {
  title: string
  subtitle?: string
  description?: ReactNode
  /** Buttons or links under the heading. */
  actions?: ReactNode
  center?: boolean
}

/** A section's two-tone headline, with an optional paragraph and actions. Centred for the page's main beats. */
export const Heading = ({
  title,
  subtitle,
  description,
  actions,
  center = false,
}: HeadingProps) => (
  <Box
    flexDirection="column"
    alignItems={center ? 'center' : 'start'}
    textAlign={center ? 'center' : 'left'}
    rowGap="xl"
  >
    <Box flexDirection="column">
      <OrbitHeading level={2} size="m" textWrap="balance">
        {title}
      </OrbitHeading>
      {subtitle ? (
        <OrbitHeading as="p" size="m" color="text-secondary" textWrap="balance">
          {subtitle}
        </OrbitHeading>
      ) : null}
    </Box>
    {description ? (
      <Box display="block" maxWidth="40rem">
        <OrbitHeading
          as="p"
          size="xxs"
          color="text-secondary"
          textWrap="pretty"
        >
          {description}
        </OrbitHeading>
      </Box>
    ) : null}
    {actions ? (
      <Box alignItems="center" columnGap="m" paddingTop="s">
        {actions}
      </Box>
    ) : null}
  </Box>
)

/** A quiet text link with an arrow, for the way out of a card or a quote. */
export const MoreLink = ({ href, label }: { href: string; label: string }) => (
  <Link href={href} prefetch>
    <Box
      alignItems="center"
      columnGap="xs"
      color={{ base: 'text-primary', hover: 'text-secondary' }}
      transitionProperty="colors"
      transitionDuration="fast"
    >
      <Text fontSize={3} textWrap="pretty" color="inherit">
        {label}
      </Text>
      <ArrowRight size={16} />
    </Box>
  </Link>
)
