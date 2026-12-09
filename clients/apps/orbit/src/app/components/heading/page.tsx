import { Heading, type HeadingSize, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Example,
  PageHeader,
  Prose,
  PropsTable,
  Section,
  type PropRow,
} from '@/components/docs'

const sizes: HeadingSize[] = ['2xl', 'xl', 'l', 'm', 's', 'xs', 'xxs']

const levelCode = `<Heading level={1}>Page title</Heading>
<Heading level={2}>Section</Heading>
<Heading level={3}>Subsection</Heading>`

const sizeCode = `<Heading level={2} size="s">Settings</Heading>
<Heading level={3} size="xxs">Danger zone</Heading>`

const overrideCode = `<Heading level={2} size="m" color="text-secondary">
  Muted heading
</Heading>
<Heading level={1} fontSize={{ base: 7, lg: 10 }}>
  Responsive override
</Heading>`

const asCode = `<Heading as="span" size="xxs">
  Looks like a heading, stays out of the outline
</Heading>`

const headingProps: PropRow[] = [
  {
    name: 'level',
    type: '1 | 2 | 3 | 4 | 5 | 6',
    description: 'Outline level. Renders h1 to h6. Required unless as is set.',
  },
  {
    name: 'as',
    type: "'p' | 'span' | 'div' | 'strong' | 'label'",
    description:
      'Renders heading styles on a non-heading element. Replaces level, and size becomes required.',
  },
  {
    name: 'size',
    type: 'HeadingSize',
    default: 'from level',
    description:
      "xxs | xs | s | m | l | xl | 2xl. Level 1 defaults to '2xl', 2 to 'xl', 3 to 'l', 4 to 'm', 5 to 's' and 6 to 'xs'.",
  },
  {
    name: 'fontSize, fontWeight, lineHeight, …',
    type: 'TypographyProps',
    description:
      'Every Text typography prop, responsive. Each one overrides what size sets.',
  },
]

export default function HeadingPage() {
  return (
    <>
      <PageHeader
        title="Heading"
        description="A Text with heading semantics: level picks the element, size picks the look."
      />

      <Section title="Overview">
        <Prose>
          <Text fontSize={3} textWrap="pretty">
            Heading separates the document outline from the visual scale. level
            is required and renders h1 to h6; size is optional and defaults from
            level. The large sizes use the display family, every size steps up
            at the md breakpoint, and headings get the display font features.
          </Text>
        </Prose>
      </Section>

      <Section
        title="Levels"
        description="Without size, each level gets a matching default size."
      >
        <Example code={levelCode} align="stretch">
          <Heading level={1}>Page title</Heading>
          <Heading level={2}>Section</Heading>
          <Heading level={3}>Subsection</Heading>
        </Example>
      </Section>

      <Section
        title="Sizes"
        description="Set size when the outline and the visual weight differ."
      >
        <Example code={sizeCode} align="stretch">
          <Box flexDirection="column" rowGap="l" width="100%">
            {sizes.map((size) => (
              <Box key={size} flexDirection="column" rowGap="xs">
                <Text fontFamily="mono" color="text-secondary">
                  size=&quot;{size}&quot;
                </Text>
                <Heading level={2} size={size}>
                  The quick brown fox
                </Heading>
              </Box>
            ))}
          </Box>
        </Example>
      </Section>

      <Section
        title="Overrides"
        description="Any Text prop wins over the size defaults, including responsive values."
      >
        <Example code={overrideCode} align="stretch">
          <Heading level={2} size="m" color="text-secondary">
            Muted heading
          </Heading>
          <Heading level={1} fontSize={{ base: 7, lg: 10 }}>
            Responsive override
          </Heading>
        </Example>
      </Section>

      <Section
        title="Outside the outline"
        description="For text that should look like a heading without being one, set as instead of level."
      >
        <Example code={asCode} align="stretch">
          <Heading as="span" size="xxs">
            Looks like a heading, stays out of the outline
          </Heading>
        </Example>
      </Section>

      <Section title="Props">
        <PropsTable rows={headingProps} slug="heading" />
      </Section>
    </>
  )
}
