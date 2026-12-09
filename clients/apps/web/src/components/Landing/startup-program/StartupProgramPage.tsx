'use client'

import { Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Section } from '../Section'
import { StartupProgramFAQ } from './StartupProgramFAQ'
import { StartupProgramForm } from './StartupProgramForm'
import { StartupProgramHero } from './StartupProgramHero'
import { VolumetricSlices } from '../graphics/VolumetricSlices'

export const StartupProgramPage = () => {
  return (
    <Box flexDirection="column">
      <Box
        alignItems="center"
        flexDirection="column"
        paddingVertical="2xl"
        rowGap="xl"
      >
        <Box width="16rem" aspectRatio="1 / 1">
          <VolumetricSlices />
        </Box>
        <Heading level={1} size="l">
          Startup Program
        </Heading>
        <Heading as="p" size="xxs" textAlign="center" color="text-secondary">
          An entire year on our most generous plan. For free.
        </Heading>
      </Box>

      <Box width="4rem" marginTop="2xl" />

      <Section>
        <Box
          display="grid"
          gridTemplateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }}
          gap={{ base: 'xl', md: '3xl' }}
        >
          <StartupProgramHero />
          <StartupProgramForm />
        </Box>
      </Section>

      <Section>
        <StartupProgramFAQ />
      </Section>
    </Box>
  )
}
