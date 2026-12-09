import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button, Grid, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ComponentType, PropsWithChildren } from 'react'
import { FeatureChapter, HairlineRow, SectionTitle } from './FeatureChapter'

export interface FeaturePageHeaderProps {
  title: string
  description: string
  graphic: ComponentType
  docsHref?: string
}

export const FeaturePageHeader = ({
  title,
  description,
  graphic: Graphic,
  docsHref,
}: FeaturePageHeaderProps) => (
  <Box
    as="section"
    width="100%"
    paddingTop={{ base: 'm', md: '3xl' }}
    paddingBottom={{ base: '3xl', md: '5xl' }}
  >
    <Grid
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: '3xl', lg: 'l' }}
    >
      <Box
        flexDirection="column"
        justifyContent="between"
        alignItems="start"
        rowGap="3xl"
      >
        <Box flexDirection="column">
          <Heading level={1} size="m" textWrap="balance">
            {title}
          </Heading>
          <Heading as="p" size="m" color="text-secondary" textWrap="balance">
            {description}
          </Heading>
        </Box>
        <Box alignItems="center" columnGap="m">
          <GetStartedButton size="lg" text="Get Started" />
          {docsHref ? (
            <a href={docsHref}>
              <Button size="lg" variant="secondary">
                Documentation
              </Button>
            </a>
          ) : null}
        </Box>
      </Box>
      <Box
        aspectRatio="4 / 3"
        alignItems="center"
        justifyContent="center"
        padding={{ base: 'xl', md: '3xl' }}
        backgroundColor="background-secondary"
      >
        <Box display="block" height="100%" aspectRatio="1 / 1">
          <Graphic />
        </Box>
      </Box>
    </Grid>
  </Box>
)

export const FeaturePageIntro = ({ children }: PropsWithChildren) => (
  <FeatureChapter
    content={
      <Heading as="p" size="s" textWrap="pretty">
        {children}
      </Heading>
    }
  />
)

export const FeatureHighlight = ({ children }: PropsWithChildren) => (
  <Heading as="strong" size="xxs">
    {children}
  </Heading>
)

export const FeatureSection = ({
  title,
  children,
}: PropsWithChildren<{ title: string }>) => (
  <FeatureChapter
    aside={<SectionTitle>{title}</SectionTitle>}
    content={
      <Heading as="div" size="xxs" color="text-secondary" textWrap="pretty">
        <Box flexDirection="column" rowGap="xl">
          {children}
        </Box>
      </Heading>
    }
  />
)

export const FeatureSplit = ({
  title,
  description,
  bullets,
}: {
  title: string
  description: string
  bullets: { title: string; description: string }[]
}) => (
  <FeatureChapter
    aside={
      <Box flexDirection="column" rowGap="l" maxWidth="32rem">
        <SectionTitle>{title}</SectionTitle>
        <Heading as="p" size="xxs" color="text-secondary" textWrap="pretty">
          {description}
        </Heading>
      </Box>
    }
    content={
      <Box flexDirection="column">
        {bullets.map((bullet) => (
          <HairlineRow key={bullet.title}>
            <Heading level={3} size="xxs">
              {bullet.title}
            </Heading>
            <Heading as="p" size="xxs" color="text-secondary" textWrap="pretty">
              {bullet.description}
            </Heading>
          </HairlineRow>
        ))}
      </Box>
    }
  />
)

export const FeatureRichList = ({
  title,
  description,
  items,
}: {
  title: string
  description?: string
  items: { title: string; description: string }[]
}) => (
  <FeatureChapter
    aside={<SectionTitle>{title}</SectionTitle>}
    content={
      description ? (
        <Heading as="p" size="xs" color="text-secondary" textWrap="pretty">
          {description}
        </Heading>
      ) : null
    }
  >
    <Box flexDirection="column">
      {items.map((item, index) => (
        <HairlineRow key={item.title}>
          <Grid
            templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
            gap={{ base: 's', lg: 'l' }}
          >
            <Box columnGap="xl">
              <Heading
                as="p"
                size="xxs"
                color="text-secondary"
                fontVariantNumeric="tabular-nums"
              >
                {String(index + 1).padStart(2, '0')}
              </Heading>
              <Heading level={3} size="xxs">
                {item.title}
              </Heading>
            </Box>
            <Heading as="p" size="xxs" color="text-secondary" textWrap="pretty">
              {item.description}
            </Heading>
          </Grid>
        </HairlineRow>
      ))}
    </Box>
  </FeatureChapter>
)

export interface FeatureCard {
  title: string
  description: string
}

export const FeatureCardGrid = ({ cards }: { cards: FeatureCard[] }) => (
  <Box display="block" width="100%" paddingBottom={{ base: '4xl', md: '5xl' }}>
    <Grid
      templateColumns={{
        base: '1fr',
        md: 'repeat(2, 1fr)',
        xl: 'repeat(4, 1fr)',
      }}
      gap="l"
    >
      {cards.map((card) => (
        <Box
          key={card.title}
          height="100%"
          flexDirection="column"
          rowGap="s"
          padding="xl"
          backgroundColor="background-secondary"
        >
          <Heading level={3} size="xxs">
            {card.title}
          </Heading>
          <Text fontSize={3} color="text-secondary" textWrap="pretty">
            {card.description}
          </Text>
        </Box>
      ))}
    </Grid>
  </Box>
)

export const FeatureCTA = ({
  title,
  description,
}: {
  title: string
  description?: string
}) => (
  <Box
    as="section"
    width="100%"
    flexDirection="column"
    alignItems="center"
    rowGap="3xl"
    paddingVertical={{ base: '4xl', md: '5xl' }}
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <Box flexDirection="column" alignItems="center" textAlign="center">
      <Heading level={2} size="xs" textWrap="balance">
        {title}
      </Heading>
      {description ? (
        <Heading as="p" size="xs" color="text-secondary" textWrap="balance">
          {description}
        </Heading>
      ) : null}
    </Box>
    <GetStartedButton size="lg" text="Get Started" />
  </Box>
)

export const FeaturePageLayout = ({ children }: PropsWithChildren) => (
  <Box width="100%" flexDirection="column">
    {children}
  </Box>
)
