import { Box } from '@polar-sh/orbit/Box'
import {
  PageHeader,
  Section,
  Prose,
  Example,
  PropsTable,
} from '@/components/docs'
import type { PropRow } from '@/components/docs'
import { Heading, Text } from '@polar-sh/orbit'
import type { HeadingSize, TextColorToken } from '@polar-sh/orbit'

const HEADING_SIZES: HeadingSize[] = ['2xl', 'xl', 'l', 'm', 's', 'xs', 'xxs']

const COLORS: TextColorToken[] = [
  'text-primary',
  'text-secondary',
  'text-tertiary',
  'text-disabled',
  'text-accent',
  'text-success',
  'text-warning',
  'text-danger',
]

const PROPS: PropRow[] = [
  {
    name: 'as',
    type: 'p | span | label | h1..h6 | ...',
    default: 'p',
    description: 'Underlying HTML element. Never inferred from size.',
  },
  {
    name: 'fontSize',
    type: '1 … 12',
    default: '2',
    description: 'Step on the type scale.',
  },
  {
    name: 'fontWeight',
    type: 'light | book | regular | medium | semibold',
    description: 'Font weight token.',
  },
  {
    name: 'lineHeight',
    type: 'none | tight | snug | normal | relaxed',
    default: 'normal',
    description: 'Line height token.',
  },
  {
    name: 'fontFamily',
    type: 'sans | display | mono',
    default: 'sans',
    description: 'Font family token.',
  },
  {
    name: 'color',
    type: "TextColorToken | 'inherit'",
    default: 'text-primary',
    description: 'Foreground color. Use inherit to adopt a parent Box color.',
  },
  {
    name: 'textAlign',
    type: 'left | center | right | justify',
    description: 'Text alignment.',
  },
  {
    name: 'textWrap',
    type: 'wrap | nowrap | balance | pretty',
    description: 'Wrapping behavior.',
  },
  {
    name: 'lineClamp',
    type: 'number',
    description: 'Clamps to one line with an ellipsis (1) or to N lines.',
  },
]

const ALIGN_CODE = `<Text fontSize={3} textWrap="balance" textAlign="center">
  Balanced, centered copy
</Text>`

export default function TypographyPage() {
  return (
    <>
      <PageHeader
        title="Typography"
        description="Text is the typography primitive for every text node, and Heading adds heading semantics on top. Choose tokens for size, weight and tone, and an element for semantics."
      />

      <Section
        title="Heading sizes"
        description="Heading uses the display face at the larger sizes and steps up one size at the md breakpoint."
      >
        <Box flexDirection="column" rowGap="xl">
          {HEADING_SIZES.map((size) => (
            <Box
              key={size}
              alignItems="baseline"
              justifyContent="between"
              columnGap="l"
              flexWrap="wrap"
            >
              <Heading as="span" size={size}>
                The quick brown fox
              </Heading>
              <Text fontFamily="mono">size=&quot;{size}&quot;</Text>
            </Box>
          ))}
        </Box>
      </Section>

      <Section
        title="Colors"
        description="Color tokens convey tone and status, resolved for light and dark mode."
      >
        <Box flexDirection="column" rowGap="m">
          {COLORS.map((color) => (
            <Box key={color} alignItems="baseline" columnGap="l">
              <Box minWidth={128}>
                <Text fontFamily="mono">{color}</Text>
              </Box>
              <Text fontSize={3} textWrap="pretty" color={color}>
                The quick brown fox jumps over the lazy dog
              </Text>
            </Box>
          ))}
        </Box>
      </Section>

      <Section
        title="Alignment and wrap"
        description="Control flow with textAlign and textWrap. Use balance for short headings and pretty for long paragraphs."
      >
        <Prose>
          <Text fontSize={3} textWrap="pretty">
            textWrap maps to CSS text-wrap. Use balance to even out short,
            multi-line headings and pretty to avoid orphans in body copy.
          </Text>
        </Prose>
        <Example align="stretch" code={ALIGN_CODE}>
          <Box maxWidth={280} marginHorizontal="auto">
            <Text fontSize={3} textWrap="balance" textAlign="center">
              Balanced, centered copy that wraps evenly across its lines
            </Text>
          </Box>
        </Example>
      </Section>

      <Section title="Props" description="The core Text API.">
        <PropsTable rows={PROPS} slug="text" />
      </Section>
    </>
  )
}
