import { StaticImage } from '@/components/Image/StaticImage'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const ALT =
  'A glass panel on a ribbed amber glass wall, holding the Polar mark between a shield and a padlock'

export const SecurityHero = () => (
  <Box
    as="section"
    width="100%"
    flexDirection="column"
    rowGap={{ base: '3xl', md: '4xl' }}
    paddingTop={{ base: 'm', md: '3xl' }}
    paddingBottom={{ base: '3xl', md: '5xl' }}
  >
    <Box flexDirection="column">
      <Text variant="heading-m" as="h1" wrap="balance">
        Security and compliance
      </Text>
      <Text variant="heading-m" as="p" color="muted" wrap="balance">
        How Polar protects your billing data
      </Text>
    </Box>
    <Box
      display={{ base: 'none', md: 'block' }}
      position="relative"
      width="100%"
      aspectRatio="21 / 9"
      overflow="hidden"
    >
      <StaticImage
        src="/assets/landing/security/glass-wide.webp"
        alt={ALT}
        fill
        priority
        sizes="(min-width: 1280px) 1280px, 100vw"
        className="object-cover"
        unoptimized
      />
    </Box>
    <Box
      display={{ base: 'block', md: 'none' }}
      position="relative"
      width="100%"
      aspectRatio="4 / 3"
      overflow="hidden"
    >
      <StaticImage
        src="/assets/landing/security/glass.webp"
        alt={ALT}
        fill
        sizes="100vw"
        className="object-cover"
        unoptimized
      />
    </Box>
  </Box>
)
