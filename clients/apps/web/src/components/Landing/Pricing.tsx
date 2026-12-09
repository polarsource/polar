'use client'

import { CheckOutlined } from '@polar-sh/orbit/icons'
import { Button, Grid, Text, Heading as OrbitHeading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import GetStartedButton from '../Auth/GetStartedButton'
import { Heading, Section } from './home/kit'
import { Sheet } from './story/Frame'

export type Tier = {
  name: string
  desc: string
  free?: boolean
  price?: string
  period?: string
  fees: string[]
  features: string[]
}

export const TIERS: Tier[] = [
  {
    name: 'Starter',
    free: true,
    desc: 'For validating ideas.',
    fees: ['5.00% + 50¢ per transaction'],
    features: ['All features to sell', 'Standard support'],
  },
  {
    name: 'Pro',
    price: '$20',
    period: '/month',
    desc: 'For builders & early teams.',
    fees: ['3.80% + 40¢ per transaction'],
    features: ['Preview access to new features', 'Prioritized support'],
  },
  {
    name: 'Growth',
    price: '$100',
    period: '/month',
    desc: 'For scaling startups.',
    fees: ['3.60% + 35¢ per transaction'],
    features: ['Preview access to new features', 'Prioritized support'],
  },
  {
    name: 'Scale',
    price: '$400',
    period: '/month',
    desc: 'For fast growing businesses.',
    fees: ['3.40% + 30¢ per transaction'],
    features: [
      'Preview access to new features',
      'Shared Slack channel',
      'P1 Support',
      'Single Sign-On',
    ],
  },
] as const

export const Pricing = () => (
  <>
    <span id="pricing" className="block scroll-mt-12 md:scroll-mt-28" />
    <Section divided>
      <Heading
        center
        title="Pricing that scales with you"
        subtitle="Start free, upgrade as you grow"
        actions={
          <>
            <GetStartedButton size="default" />
            <Link href="mailto:support@polar.sh">
              <Button variant="secondary">Contact Sales</Button>
            </Link>
          </>
        }
      />
      <Grid
        templateColumns={{
          base: '1fr',
          md: 'repeat(2, 1fr)',
          xl: 'repeat(4, 1fr)',
        }}
        gap="xs"
      >
        {TIERS.map((tier) => (
          <TierSheet key={tier.name} tier={tier} />
        ))}
      </Grid>
    </Section>
  </>
)

/** A tier as a sheet in the Polar window: price and fee as lines, its features anchored at the bottom. */
export const TierSheet = ({ tier }: { tier: Tier }) => (
  <Sheet
    large
    title={tier.name}
    aside={<Text color="text-secondary">{tier.desc.replace(/\.$/, '')}</Text>}
  >
    <Box alignItems="baseline" columnGap="s">
      <OrbitHeading as="p" size="s" fontVariantNumeric="tabular-nums">
        {tier.free ? 'Free' : tier.price}
      </OrbitHeading>
      {tier.period ? (
        <Text fontSize={3} textWrap="pretty" color="text-secondary">
          {tier.period}
        </Text>
      ) : null}
    </Box>
    <Box flexDirection="column" rowGap="s">
      {tier.fees.map((fee) => (
        <Box
          key={fee}
          justifyContent="between"
          alignItems="baseline"
          columnGap="l"
        >
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            Transaction fee
          </Text>
          <Text
            fontSize={3}
            textWrap="pretty"
            fontVariantNumeric="tabular-nums"
          >
            {fee.replace(' per transaction', '')}
          </Text>
        </Box>
      ))}
    </Box>
    <div className="mt-auto pt-8" />
    <Box
      as="ul"
      paddingTop="l"
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      flexDirection="column"
      rowGap="s"
    >
      {tier.features.map((feature) => (
        <Box
          as="li"
          key={feature}
          display="flex"
          alignItems="center"
          columnGap="s"
        >
          <CheckOutlined fontSize="inherit" />
          <Text fontSize={3} textWrap="pretty">
            {feature}
          </Text>
        </Box>
      ))}
    </Box>
  </Sheet>
)
