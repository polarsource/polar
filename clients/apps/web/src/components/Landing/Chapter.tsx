import { Grid, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { PropsWithChildren, ReactNode } from 'react'

interface ChapterMarkerProps {
  index?: string
  name: string
  note?: string
}

/** The chapter's name, with an optional muted line under it. A leading number, as in "03 Charge", is set muted ahead of it. */
const ChapterMarker = ({ name, note }: ChapterMarkerProps) => {
  const [, number, label] = name.match(/^(\d+)\s+(.*)$/) ?? [null, null, name]
  return (
    <Box
      flexDirection="column"
      alignItems="start"
      display={{ md: 'flex', base: 'none' }}
    >
      <Heading as="p" size="s">
        {number ? (
          <Heading as="span" size="s" color="text-secondary">
            <span className="mr-4">{number}</span>
          </Heading>
        ) : null}
        {label}
      </Heading>
      {note ? (
        <Heading as="p" size="s" color="text-secondary">
          {note}
        </Heading>
      ) : null}
    </Box>
  )
}

interface ChapterHeadlineProps {
  title: string
  subtitle: string
}

export const ChapterHeadline = ({ title, subtitle }: ChapterHeadlineProps) => (
  <Box flexDirection="column">
    <Heading level={2} size="s" textWrap="balance">
      {title}
    </Heading>
    <Heading as="p" size="s" color="text-secondary" textWrap="balance">
      {subtitle}
    </Heading>
  </Box>
)

export type ChapterProps = PropsWithChildren<{
  id?: string
  index?: string
  name?: string
  /** A muted line under the name. */
  nameNote?: string
  title: string
  subtitle: string
  description?: ReactNode
  cta?: ReactNode
  /** The hairline over the chapter; off where the section before it already closes with one. */
  rule?: boolean
}>

/**
 * A full-width narrative chapter: a hairline top border, a header row with
 * the chapter marker on the left and a two-tone headline plus supporting
 * description on the right, then the chapter's content spanning the entire
 * viewport width. Chapters without an index/name keep the same column rhythm
 * with an empty marker cell.
 */
export const Chapter = ({
  id,
  index,
  name,
  nameNote,
  title,
  subtitle,
  description,
  cta,
  rule = true,
  children,
}: ChapterProps) => (
  <Box
    as="section"
    id={id}
    width="100%"
    flexDirection="column"
    rowGap={{ base: '3xl', md: '5xl' }}
    paddingVertical={{ base: '4xl', md: '5xl' }}
    marginVertical={{ base: 'none', md: '2xl' }}
    borderTopWidth={rule ? 1 : 0}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <Grid
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: '2xl', lg: 'l' }}
    >
      {name ? (
        <ChapterMarker index={index} name={name} note={nameNote} />
      ) : (
        <Box display={{ base: 'none', lg: 'flex' }} />
      )}
      <Box flexDirection="column" rowGap="4xl" alignItems="start">
        <ChapterHeadline title={title} subtitle={subtitle} />
        {description ? (
          <Box display="block" width="100%">
            <Heading as="p" size="xs" color="text-secondary" textWrap="pretty">
              {description}
            </Heading>
          </Box>
        ) : null}
        {cta ? (
          <Box alignItems="center" columnGap="l" paddingTop="s">
            {cta}
          </Box>
        ) : null}
      </Box>
    </Grid>
    {children}
  </Box>
)
