import { Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const PRINCIPLES = [
  {
    title: 'Own the outcome',
    description: 'Take problems end to end with high ownership & autonomy.',
  },
  {
    title: 'Build in the open',
    description:
      'Polar is open source. We build in public, with our community.',
  },
  {
    title: 'Obsess over developers',
    description: 'Great developer experience is the product.',
  },
  {
    title: 'Keep the team small',
    description: 'Fewer people with more ownership. Wear multiple hats.',
  },
  {
    title: 'Design by subtraction',
    description: "Say no often. Clarity comes from what's removed.",
  },
]

export const HowWeWork = () => (
  <Box as="ul" flexDirection="column">
    {PRINCIPLES.map((principle, index) => (
      <Box
        key={principle.title}
        as="li"
        display="flex"
        flexDirection={{ base: 'column', md: 'row' }}
        rowGap="l"
        columnGap="xl"
        paddingVertical="xl"
        borderTopWidth={index > 0 ? 1 : 0}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Box flex={1} alignItems="baseline" columnGap="l">
          <Heading
            as="span"
            size="xs"
            color="text-secondary"
            fontVariantNumeric="tabular-nums"
          >
            {String(index + 1).padStart(2, '0')}
          </Heading>
          <Heading level={3} size="xs">
            {principle.title}
          </Heading>
        </Box>
        <Box flex={1}>
          <Heading as="p" size="xs" color="text-secondary">
            {principle.description}
          </Heading>
        </Box>
      </Box>
    ))}
  </Box>
)
