import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Chapter } from '../Landing/Chapter'
import { brandSections } from './brand'
import { type Board, STORY_BOARDS, SYSTEM_BOARDS } from './posters/boards'

const SHEETS_PER_BOARD = 3

const PosterBoard = ({ board, offset }: { board: Board; offset: number }) => (
  <Box
    backgroundColor="background-secondary"
    padding={{ base: 'l', md: '3xl' }}
    flexDirection="column"
    rowGap={{ base: 'xl', md: '2xl' }}
  >
    {board.act ? (
      <Box justifyContent="between" alignItems="baseline" columnGap="l">
        <Box alignItems="baseline" columnGap="m">
          <Text
            fontSize={1}
            lineHeight="snug"
            as="span"
            color="text-secondary"
            fontFamily="mono"
          >
            ACT {board.act.numeral}
          </Text>
          <Text fontWeight="medium" as="h3">
            {board.act.title}
          </Text>
        </Box>
        <Text fontSize={1} lineHeight="snug" as="span" color="text-secondary">
          {board.act.lead}
        </Text>
      </Box>
    ) : null}
    <Grid
      templateColumns={{ base: '1fr', sm: 'repeat(3, 1fr)' }}
      gap={{ base: 'xl', md: 'l' }}
    >
      {board.sheets.map(({ caption, Poster }, index) => (
        <Box key={caption} flexDirection="column" rowGap="m">
          <Poster />
          <Box columnGap="m">
            <Text
              fontSize={1}
              lineHeight="snug"
              as="span"
              color="text-secondary"
              fontVariantNumeric="tabular-nums"
            >
              {String(offset + index + 1).padStart(2, '0')}
            </Text>
            <Text
              fontSize={1}
              lineHeight="snug"
              as="span"
              color="text-secondary"
            >
              {caption}
            </Text>
          </Box>
        </Box>
      ))}
    </Grid>
  </Box>
)

const BOARDS = [...SYSTEM_BOARDS, ...STORY_BOARDS]

export function MarketingSection() {
  return (
    <Chapter
      id={brandSections[5].id}
      index={brandSections[5].index}
      name={brandSections[5].label}
      title="The product, said out loud"
      subtitle="Marketing is how Polar explains itself"
      description="Every sheet, post and billboard is built from the same grid, type and figures as the product. We show the thing itself, an event, a meter, an invoice, in the words engineers use."
    >
      <Box flexDirection="column" rowGap={{ base: '3xl', md: '5xl' }}>
        <Box flexDirection="column" rowGap="l">
          {BOARDS.map((board, index) => (
            <PosterBoard
              key={board.sheets.map(({ caption }) => caption).join('|')}
              board={board}
              offset={index * SHEETS_PER_BOARD}
            />
          ))}
        </Box>
      </Box>
    </Chapter>
  )
}
