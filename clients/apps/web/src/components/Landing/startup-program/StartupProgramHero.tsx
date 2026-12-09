'use client'

import { ArrowForward, CheckOutlined } from '@polar-sh/orbit/icons'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { TIERS } from '../Pricing'

const STATS = [
  { value: 'Free', label: 'Scale tier' },

  { value: '12 months', label: 'Program length' },
]

const SCALE_FEATURES = TIERS[3].features

export const StartupProgramHero = () => {
  return (
    <Box flexDirection="column" rowGap="3xl">
      <Box flexDirection="column" rowGap="2xl">
        <Heading as="p" size="xs" textWrap="balance">
          Handle usage-based billing, global tax compliance and real-time cost
          analytics in one platform, so you can scale your business without the
          operational drag.
        </Heading>
      </Box>

      <Box flexDirection="row">
        {STATS.map((s, i) => (
          <Box
            key={s.label}
            flexDirection="column"
            rowGap="xs"
            paddingHorizontal="xl"
            paddingLeft={i === 0 ? 'none' : 'xl'}
            borderLeftWidth={i === 0 ? 0 : 1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Text fontSize={3} textWrap="pretty" color="text-secondary">
              {s.label}
            </Text>
            <Text fontSize={3} textWrap="pretty">
              {s.value}
            </Text>
          </Box>
        ))}
      </Box>

      <Box
        flexDirection="column"
        rowGap="xl"
        padding={{
          base: 'xl',
          md: '3xl',
        }}
        backgroundColor="background-secondary"
      >
        <Box flexDirection="column" rowGap="m">
          <Heading level={2} size="s">
            Scale
          </Heading>
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            For fast growing businesses
          </Text>
        </Box>

        <Box flexDirection="column" rowGap="s">
          <Box flexDirection="row" alignItems="baseline" columnGap="m">
            <Heading as="p" size="s">
              Free
            </Heading>
            <Text fontSize={3} textWrap="pretty" color="text-secondary">
              for 1 year
            </Text>
          </Box>
        </Box>

        <Box flexDirection="column" rowGap="m">
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            Transaction Fee
          </Text>
          <Text fontSize={3} textWrap="pretty">
            3.40% + 30¢ per transaction
          </Text>
        </Box>

        <Box flexDirection="column" rowGap="m">
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            Features
          </Text>
          <Box flexDirection="column" rowGap="xs">
            {SCALE_FEATURES.map((f) => (
              <Box
                key={f}
                flexDirection="row"
                alignItems="center"
                columnGap="s"
              >
                <CheckOutlined fontSize="inherit" />
                <Text fontSize={3} textWrap="pretty">
                  {f}
                </Text>
              </Box>
            ))}
          </Box>
        </Box>
      </Box>

      <Link href="/resources/pricing">
        <Box
          display="inline-flex"
          flexDirection="row"
          alignItems="center"
          columnGap="xs"
          color={{ base: 'text-secondary', hover: 'text-primary' }}
        >
          <Text fontSize={3} textWrap="pretty" color="inherit">
            More about our pricing
          </Text>
          <ArrowForward fontSize="inherit" />
        </Box>
      </Link>
    </Box>
  )
}
