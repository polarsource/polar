import { Grid } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Heading, MoreLink, Section } from './kit'
import { Plate } from './Plate'

const PLATES = [
  {
    src: '/assets/landing/versioning/config-text.webp',
    alt: 'Three dark sheets fanned on a diagonal, the top one printed with polar.config.ts and one price changed from 29 to 39 dollars',
    title: 'Pricing lives in a file',
    desc: 'Events, meters, benefits and products live in polar.config.ts and ship as pull requests, reviewed like any other change.',
  },
  {
    src: '/assets/landing/versioning/history.webp',
    alt: 'A stack of dark sheets, one per catalog version, each labelled with its change and the date it was published',
    title: 'Every publish is a version',
    desc: 'Each publish adds one to your catalog’s history. New checkouts always sell from the latest.',
  },
  {
    src: '/assets/landing/versioning/archive.webp',
    alt: 'Versions 10, 11 and 12 laid out as cards, the older two marked Archived',
    title: 'Subscribers keep their version',
    desc: 'Existing subscribers keep their plan until you move them. New checkouts get the latest version.',
  },
]

/** Catalog versioning: the claim, the way to the feature page, and three plates: the file, its history, and what subscribers keep. */
export const Versioning = () => (
  <Section id="versioning">
    <Box
      flexDirection={{ base: 'column', md: 'row' }}
      alignItems={{ base: 'start', md: 'end' }}
      justifyContent="between"
      gap="xl"
    >
      <Heading
        title="Pricing as code"
        subtitle="Edit a file. Publish a version."
      />
      <MoreLink href="/features/versioning" label="Explore versioning" />
    </Box>
    <Grid
      templateColumns={{
        base: '1fr',
        md: 'repeat(2, 1fr)',
        xl: 'repeat(3, 1fr)',
      }}
      gap="2xl"
    >
      {PLATES.map((plate) => (
        <Plate
          key={plate.src}
          title={plate.title}
          desc={plate.desc}
          image={{ src: plate.src, alt: plate.alt }}
        />
      ))}
    </Grid>
  </Section>
)
