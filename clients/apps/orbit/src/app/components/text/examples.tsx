import { Box } from '@polar-sh/orbit/Box'
import {
  formatNumber,
  Text,
  type FontSizeToken,
  type TextColorToken,
} from '@polar-sh/orbit'

const fontSizes: FontSizeToken[] = [12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

const colors: TextColorToken[] = [
  'text-primary',
  'text-secondary',
  'text-tertiary',
  'text-disabled',
  'text-accent',
  'text-success',
  'text-warning',
  'text-danger',
  'text-inverse',
]

const rule = {
  paddingBottom: 'l',
  borderBottomWidth: 1,
  borderStyle: 'solid',
  borderColor: 'border-secondary',
} as const

export function ScaleSamples() {
  return (
    <Box flexDirection="column" rowGap="l" width="100%">
      {fontSizes.map((size) => (
        <Box key={size} flexDirection="column" rowGap="xs" {...rule}>
          <Text fontFamily="mono" color="text-secondary">
            fontSize={`{${size}}`}
          </Text>
          <Text fontSize={size} lineHeight="tight">
            The quick brown fox
          </Text>
        </Box>
      ))}
    </Box>
  )
}

const numberValues = [3290033, 48200, 1500, 42]

export function NumberSamples() {
  return (
    <Box flexDirection="column" rowGap="m" width="100%">
      {numberValues.map((value) => (
        <Box
          key={value}
          alignItems="baseline"
          justifyContent="between"
          columnGap="l"
          {...rule}
          paddingBottom="m"
        >
          <Text fontFamily="mono" color="text-secondary">
            {value}
          </Text>
          <Box alignItems="baseline" columnGap="xl">
            <Text fontSize={3} fontVariantNumeric="tabular-nums">
              {formatNumber(value)}
            </Text>
            <Text
              fontSize={3}
              color="text-secondary"
              fontVariantNumeric="tabular-nums"
            >
              {formatNumber(value, 'compact')}
            </Text>
          </Box>
        </Box>
      ))}
    </Box>
  )
}

const clampSentence =
  'Orbit is the Polar design system: tokens, primitives and components for building product interfaces quickly and consistently.'

export function ClampSamples() {
  return (
    <Box flexDirection="column" rowGap="xl" width="100%" maxWidth={360}>
      {[1, 2].map((lines) => (
        <Box key={lines} flexDirection="column" rowGap="xs">
          <Text fontFamily="mono" color="text-secondary">
            lineClamp={`{${lines}}`}
          </Text>
          <Text fontSize={3} lineClamp={lines}>
            {clampSentence}
          </Text>
        </Box>
      ))}
    </Box>
  )
}

export function ColorSamples() {
  return (
    <Box flexDirection="column" rowGap="m" width="100%">
      {colors.map((color) => (
        <Box key={color} alignItems="baseline" columnGap="m">
          <Box width={128} flexShrink={0}>
            <Text fontFamily="mono">{color}</Text>
          </Box>
          {color === 'text-inverse' ? (
            <Box
              paddingHorizontal="m"
              paddingVertical="xs"
              borderRadius="s"
              backgroundColor="background-inverse"
            >
              <Text color={color}>Sample text in this color</Text>
            </Box>
          ) : (
            <Text color={color}>Sample text in this color</Text>
          )}
        </Box>
      ))}
    </Box>
  )
}

const DOS = [
  'Use Heading for headings: level for the outline, size for the look.',
  'Set typography with token props (fontSize, fontWeight, lineHeight), responsive where the layout needs it.',
  'Use color="inherit" to adopt a parent Box color, for example to animate hover and active states.',
  'Format numbers with formatNumber and add fontVariantNumeric="tabular-nums" when figures sit in a column.',
  'Compose layout and spacing with Box around Text.',
  'For truncation that reveals the full text in a tooltip on hover, use the Truncated component; use lineClamp for plain clamping.',
]

const DONTS = [
  'Do not reach for a class to set size, weight, color or leading. Text has no className prop.',
  'Do not encode hierarchy with size alone. Pick the Heading level from the outline.',
  'Do not pre-format numbers with toLocaleString. formatNumber pins the locale so server and client agree.',
  'Do not nest layout containers inside Text. Keep children to text and inline content.',
  'Do not render a skeleton by hand. Put Skeleton inside the Text it stands in for.',
]

function PracticeList({
  title,
  items,
  tone,
}: {
  title: string
  items: string[]
  tone: 'text-success' | 'text-danger'
}) {
  return (
    <Box
      flexDirection="column"
      rowGap="m"
      flexGrow={1}
      flexBasis={0}
      minWidth={240}
      padding="xl"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Text color={tone}>{title}</Text>
      <Box
        as="ul"
        flexDirection="column"
        rowGap="m"
        margin="none"
        padding="none"
      >
        {items.map((item) => (
          <Box
            as="li"
            key={item}
            display="flex"
            columnGap="m"
            alignItems="start"
          >
            <Text color={tone}>{tone === 'text-success' ? '✓' : '✗'}</Text>
            <Text>{item}</Text>
          </Box>
        ))}
      </Box>
    </Box>
  )
}

export function BestPractices() {
  return (
    <Box
      flexDirection={{ base: 'column', md: 'row' }}
      columnGap="l"
      rowGap="l"
      width="100%"
      alignItems="stretch"
    >
      <PracticeList title="Do" tone="text-success" items={DOS} />
      <PracticeList title="Avoid" tone="text-danger" items={DONTS} />
    </Box>
  )
}
