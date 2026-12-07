import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { ConnectWith } from './ConnectWith'
import { HeroPanels } from './HeroPanels'

/** The headline and the way in, then the dashboard taken apart into three stacked panels. */
export const Hero = () => (
  <Box
    as="section"
    width="100%"
    flexDirection="column"
    rowGap={{ base: '3xl', md: '4xl' }}
    paddingTop={{ base: 'm', md: '3xl' }}
    paddingBottom="none"
  >
    <Box flexDirection="column" alignItems="start" rowGap="3xl">
      <Box flexDirection="column" alignItems="start" rowGap="xl">
        <Link href="/blog/pricing-as-code">
          <Box
            alignItems="center"
            columnGap="s"
            color={{ base: 'text-secondary', hover: 'text-primary' }}
            transitionProperty="colors"
            transitionDuration="fast"
          >
            <Text variant="default" color="inherit">
              Introducing Pricing as Code
            </Text>
            <ArrowRight size={14} />
          </Box>
        </Link>
        <Box flexDirection="column">
          <Text variant="heading-m" as="h1" wrap="balance">
            Meet Polar
          </Text>
          <Text variant="heading-m" as="p" color="muted" wrap="balance">
            Billing for the intelligence era
          </Text>
        </Box>
      </Box>
      <Box alignItems="center" columnGap="2xl" rowGap="l" flexWrap="wrap">
        <GetStartedButton size="lg" text="Get Started" />
        <ConnectWith href="/integrate" />
      </Box>
    </Box>
    <HeroPanels />
  </Box>
)
