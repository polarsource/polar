import { Skeleton, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Example,
  PageHeader,
  Prose,
  PropsTable,
  Section,
  type PropRow,
} from '@/components/docs'

const singleCode = `<Text>
  <Skeleton>Loading a single line of text</Skeleton>
</Text>
<Text fontSize={6}>
  <Skeleton>$1,234.56</Skeleton>
</Text>`

const multiCode = `<Text>
  <Skeleton lines={3} />
</Text>`

const skeletonProps: PropRow[] = [
  {
    name: 'children',
    type: 'string',
    default: "'Loading...'",
    description:
      'Text the single-line placeholder is sized to. It is measured, never shown.',
  },
  {
    name: 'lines',
    type: 'number',
    default: '1',
    description:
      'Above 1, renders that many full-width lines, the last one at 60%.',
  },
]

export default function SkeletonPage() {
  return (
    <>
      <PageHeader
        title="Skeleton"
        description="A pulsing placeholder for text that is still loading."
      />

      <Section title="Overview">
        <Prose>
          <Text fontSize={3} textWrap="pretty">
            Put Skeleton inside the Text it stands in for. It inherits the font
            size and line height, so the layout does not shift when the content
            arrives. Skeleton is hidden from assistive technology.
          </Text>
        </Prose>
      </Section>

      <Section
        title="Single line"
        description="Pass placeholder text as children to size the bar to the content it replaces."
      >
        <Example code={singleCode} align="stretch">
          <Box flexDirection="column" rowGap="l" maxWidth={360}>
            <Text>
              <Skeleton>Loading a single line of text</Skeleton>
            </Text>
            <Text fontSize={6}>
              <Skeleton>$1,234.56</Skeleton>
            </Text>
          </Box>
        </Example>
      </Section>

      <Section
        title="Multiple lines"
        description="lines renders a paragraph-shaped placeholder that fills the width of its container."
      >
        <Example code={multiCode} align="stretch">
          <Box flexDirection="column" maxWidth={360}>
            <Text>
              <Skeleton lines={3} />
            </Text>
          </Box>
        </Example>
      </Section>

      <Section title="Props">
        <PropsTable rows={skeletonProps} slug="skeleton" />
      </Section>
    </>
  )
}
