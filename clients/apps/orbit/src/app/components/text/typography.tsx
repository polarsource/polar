import { formatNumber, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { PropRow } from '@/components/docs'

export const typographyCode = `<Text fontSize={4} fontWeight="medium" lineHeight="snug">
  Size, weight and leading from tokens
</Text>
<Text fontSize={{ base: 2, md: 3 }} color="text-secondary">
  Responsive, like every Box prop
</Text>
<Text fontFamily="mono" fontVariantNumeric="tabular-nums">
  {formatNumber(3290033)}
</Text>
<Text lineClamp={2}>Clamped to two lines…</Text>`

const clampSentence =
  'Orbit is the Polar design system: tokens, primitives and components for building product interfaces quickly and consistently.'

export function TypographySamples() {
  return (
    <Box flexDirection="column" rowGap="l" width="100%" maxWidth={360}>
      <Text fontSize={4} fontWeight="medium" lineHeight="snug">
        Size, weight and leading from tokens
      </Text>
      <Text fontSize={{ base: 2, md: 3 }} color="text-secondary">
        Responsive, like every Box prop
      </Text>
      <Text fontFamily="mono" fontVariantNumeric="tabular-nums">
        {formatNumber(3290033)}
      </Text>
      <Text lineClamp={2}>{clampSentence}</Text>
    </Box>
  )
}

const responsive = 'Accepts responsive and pseudo-state objects.'

export const typographyProps: PropRow[] = [
  {
    name: 'fontSize',
    type: '1 … 12',
    description: `Type scale step, 1 (12px) to 12 (96px). ${responsive}`,
  },
  {
    name: 'fontWeight',
    type: "'light' | 'book' | 'regular' | 'medium' | 'semibold'",
    description: responsive,
  },
  {
    name: 'lineHeight',
    type: "'none' | 'tight' | 'snug' | 'normal' | 'relaxed'",
    description: responsive,
  },
  {
    name: 'fontFamily',
    type: "'sans' | 'display' | 'mono'",
    description: responsive,
  },
  {
    name: 'letterSpacing',
    type: "'tight' | 'normal' | 'wide'",
    description: responsive,
  },
  {
    name: 'color',
    type: 'TextColorToken',
    default: "'text-primary'",
    description: `The same tokens as Box's color, plus text-inverse. The legacy names (muted, danger, …) still work. ${responsive}`,
  },
  {
    name: 'textAlign',
    type: "'left' | 'center' | 'right' | 'justify'",
    description: responsive,
  },
  {
    name: 'textWrap',
    type: "'wrap' | 'nowrap' | 'balance' | 'pretty'",
    description: responsive,
  },
  {
    name: 'fontVariantNumeric',
    type: "'normal' | 'tabular-nums' | …",
    description: responsive,
  },
  {
    name: 'textDecoration',
    type: "'none' | 'underline' | 'line-through' | 'overline'",
    description: responsive,
  },
  {
    name: 'lineClamp',
    type: 'number',
    description: `1 truncates to a single line with an ellipsis; higher numbers clamp to that many lines. ${responsive}`,
  },
  {
    name: 'as',
    type: "'p' | 'span' | 'label' | 'strong' | 'code' | 'h1'..'h6' | …",
    default: "'p'",
    description:
      'Underlying element. With the typography props the element is never inferred from size; use Heading for headings.',
  },
]
