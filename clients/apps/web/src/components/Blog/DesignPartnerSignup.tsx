import LogoIcon from '@/components/Brand/logos/LogoIcon'
import { DesignPartnerForm } from '@/components/Landing/design-partner/DesignPartnerForm'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

export const DesignPartnerSignup = () => (
  <Box flexDirection="column" rowGap="l">
    <Box
      flexDirection="column"
      rowGap="3xl"
      padding={{ base: 'xl', md: '3xl' }}
      backgroundColor="background-secondary"
    >
      <Box color="text-tertiary">
        <LogoIcon size={44} />
      </Box>
      <Box flexDirection="column" rowGap="m">
        <Heading level={3} size="xs">
          Become a design partner
        </Heading>
        <Text as="p" fontSize={3} textWrap="pretty" color="text-secondary">
          We&apos;d love to dig into your biggest pain points today and hear
          your thoughts on what we&apos;re building, with early access and a
          direct line to our team as we iterate together.
        </Text>
        <Text as="p" fontSize={3} textWrap="pretty" color="text-secondary">
          We review every application and will reach out if it looks like a good
          fit.
        </Text>
      </Box>
    </Box>
    <DesignPartnerForm />
  </Box>
)
