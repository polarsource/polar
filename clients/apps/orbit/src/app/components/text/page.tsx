import { Text } from '@polar-sh/orbit'
import {
  Example,
  PageHeader,
  Prose,
  PropsTable,
  Section,
} from '@/components/docs'
import {
  BestPractices,
  ClampSamples,
  ColorSamples,
  NumberSamples,
  ScaleSamples,
} from './examples'
import {
  TypographySamples,
  typographyCode,
  typographyProps,
} from './typography'

const scaleCode = `<Text fontSize={12}>The quick brown fox</Text>
…
<Text fontSize={1}>The quick brown fox</Text>`

const numberCode = `<Text fontVariantNumeric="tabular-nums">
  {formatNumber(3290033)}
</Text>
<Text fontVariantNumeric="tabular-nums">
  {formatNumber(3290033, 'compact')}
</Text>`

const clampCode = `<Text lineClamp={1}>One line, then an ellipsis…</Text>
<Text lineClamp={2}>Clamped to two lines…</Text>`

const colorCode = `<Text color="text-secondary">De-emphasised copy</Text>
<Text color="text-accent">Accent</Text>
<Text color="text-success">Saved</Text>
<Text color="text-danger">Something went wrong</Text>`

export default function TextPage() {
  return (
    <>
      <PageHeader
        title="Text"
        description="The typography primitive for every text node."
      />

      <Section
        title="Overview"
        description="Use Text for any text node, never a div with tailwind text classes. Use Heading for headings and Skeleton while text loads."
      >
        <Prose>
          <Text fontSize={3} textWrap="pretty">
            Text takes CSS-named typography props with token values, the same
            way Box takes layout props. Every prop accepts a responsive or
            pseudo-state object. A bare Text renders a p at fontSize 2 with
            lineHeight normal in text-primary; as changes the element and is
            never inferred from the size.
          </Text>
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            Text has no className and no spacing props. Compose layout and
            spacing with Box around Text.
          </Text>
        </Prose>
      </Section>

      <Section
        title="Typography props"
        description="Size, weight, leading, family and spacing come from tokens."
      >
        <Example code={typographyCode} align="stretch">
          <TypographySamples />
        </Example>
      </Section>

      <Section
        title="Type scale"
        description="fontSize steps through the scale from 1 (12px) to 12 (96px)."
      >
        <Example code={scaleCode} align="stretch">
          <ScaleSamples />
        </Example>
      </Section>

      <Section
        title="Numbers"
        description="formatNumber formats with grouping separators or compact magnitudes in a pinned locale, so server and client render the same string. Add tabular-nums to align figures in columns."
      >
        <Example code={numberCode} align="stretch">
          <NumberSamples />
        </Example>
      </Section>

      <Section
        title="Line clamp"
        description="lineClamp owns the overflow CSS: 1 truncates to one line with an ellipsis, higher numbers clamp to that many lines."
      >
        <Example code={clampCode} align="stretch">
          <ClampSamples />
        </Example>
      </Section>

      <Section
        title="Colors"
        description="color takes the same text tokens as Box, resolved for light and dark mode. text-inverse is shown on an inverse surface."
      >
        <Example code={colorCode} align="stretch">
          <ColorSamples />
        </Example>
      </Section>

      <Section
        title="Best practices"
        description="Keep typographic decisions inside Text and Heading."
      >
        <BestPractices />
      </Section>

      <Section title="Props">
        <PropsTable rows={typographyProps} slug="text" />
      </Section>
    </>
  )
}
