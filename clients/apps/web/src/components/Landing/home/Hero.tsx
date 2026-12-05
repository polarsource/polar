import GetStartedButton from '@/components/Auth/GetStartedButton'
import { StaticImage } from '@/components/Image/StaticImage'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'

const FEATURES = [
  { label: 'Event ingestion', href: '/features/event-ingestion' },
  { label: 'Real-time meters', href: '/features/meters' },
  { label: 'Usage billing', href: '/features/usage-billing' },
  { label: 'Credits', href: '/features/credits' },
  { label: 'Cost insights', href: '/features/cost-insights' },
]

/** The headline and the way in, then the product beside the pitch and the features it links to. */
export const Hero = () => (
  <Box
    as="section"
    width="100%"
    flexDirection="column"
    rowGap={{ base: '3xl', md: '4xl' }}
    paddingTop={{ base: 'm', md: '3xl' }}
    paddingBottom={{ base: '4xl', md: '5xl' }}
  >
    <Box flexDirection="column" alignItems="start" rowGap="3xl">
      <Box flexDirection="column">
        <Text variant="heading-m" as="h1" wrap="balance">
          Meet Polar
        </Text>
        <Text variant="heading-m" as="p" color="muted" wrap="balance">
          Modern billing for AI companies
        </Text>
      </Box>
      <GetStartedButton size="lg" text="Get Started" />
    </Box>
    <div className="[animation:rise_700ms_cubic-bezier(0.2,0.8,0.2,1)_150ms_both]">
      <Grid
        templateColumns={{ base: '1fr', lg: '3fr 1fr' }}
        gap="3xl"
        alignItems="center"
      >
        <Box
          display="block"
          position="relative"
          width="100%"
          aspectRatio="3 / 2"
          borderRadius="m"
          overflow="hidden"
        >
          <StaticImage
            src="/assets/landing/hero/features.webp"
            alt="Dark cards floating in the dark, each printed with the Polar mark and a product: Usage Billing, Subscriptions, Finance"
            fill
            sizes="(min-width: 1024px) 75vw, 100vw"
            className="object-cover"
            priority
            unoptimized
          />
        </Box>
        <Box flexDirection="column" rowGap="3xl">
          <Box display="block">
            <Text variant="heading-s" as="span">
              Ship usage billing today.{' '}
            </Text>
            <Text variant="heading-s" as="span" color="muted" leading="tight">
              Event-based metering, worldwide billing & unit economics, built
              in.
            </Text>
          </Box>
          <Box flexDirection="column" rowGap="s">
            <Text variant="body" color="muted">
              Features
            </Text>
            <Box as="ul" flexDirection="column" rowGap="xs">
              {FEATURES.map((feature) => (
                <Box as="li" key={feature.href}>
                  <Link href={feature.href}>
                    <Box
                      as="span"
                      color={{ base: 'text-primary', hover: 'text-secondary' }}
                      transitionProperty="colors"
                      transitionDuration="fast"
                    >
                      <Text variant="body" as="span" color="inherit">
                        {feature.label}
                      </Text>
                    </Box>
                  </Link>
                </Box>
              ))}
            </Box>
          </Box>
        </Box>
      </Grid>
    </div>
  </Box>
)
