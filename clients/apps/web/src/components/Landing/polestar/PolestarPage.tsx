import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { PropsWithChildren } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { LevelList } from '../LevelList'

const INTRODUCTION = [
  'You build the product. Polar runs your business.',
  'Cars are learning to drive themselves one level at a time. Businesses will do the same.',
]

const VISION = [
  'Every autonomous system runs the same loop. Sense, understand, decide, act. A business senses through its events and meters. It understands its customers and margins from what those events add up to. It decides by simulating a change before making it. Then it acts, and billing is a side effect.',
  'Autonomy starts with a hand on the wheel. You define the policy, agents work within it, and everything they do is open to inspection. Trust is earned level by level, until holding on no longer feels necessary.',
  'Some of the driving should never have been yours. VAT, GST and sales tax are ours to handle, as your merchant of record, wherever you sell.',
  'Level 5 is our Polestar. A business that runs itself. You set the direction.',
]

const Paragraph = ({ children }: PropsWithChildren) => (
  <Text variant="heading-xs" as="p" color="inherit" wrap="pretty">
    {children}
  </Text>
)

export const PolestarPage = () => (
  <Box
    as="article"
    width="100%"
    flexDirection="column"
    alignItems="center"
    color="text-primary"
  >
    <Box
      as="header"
      width="100%"
      alignItems="center"
      justifyContent="center"
      textAlign="center"
      minHeight={{ base: 'calc(100svh - 14rem)', md: 'calc(100svh - 8rem)' }}
    >
      <DisplayTitle size="clamp(3.25rem, 13vw, 11.5rem)">
        Our Polestar
      </DisplayTitle>
    </Box>
    <div className="w-full max-w-2xl pt-16 pb-32 md:pt-24 md:pb-56 [&_p]:font-[430]!">
      <Box flexDirection="column" rowGap="2xl">
        {INTRODUCTION.map((paragraph) => (
          <Paragraph key={paragraph}>{paragraph}</Paragraph>
        ))}
        <LevelList />
        {VISION.map((paragraph) => (
          <Paragraph key={paragraph}>{paragraph}</Paragraph>
        ))}
      </Box>
    </div>
  </Box>
)
