import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { PosterFrame, PosterHeader } from './PosterFrame'

const ROWS: [string, string, string][] = [
  ['evt_01', 'tokens.out', '$0.0024'],
  ['evt_02', 'tokens.in', '$0.0006'],
  ['evt_03', 'image.gen', '$0.0400'],
  ['evt_04', 'tokens.out', '$0.0031'],
  ['evt_05', 'seat.add', '$12.000'],
  ['evt_06', 'tokens.in', '$0.0009'],
]

const Row = ({ cells, dim }: { cells: string[]; dim?: boolean }) => (
  <Box
    display="grid"
    gridTemplateColumns="1fr 1.4fr auto"
    columnGap="m"
    opacity={dim ? 0.5 : 1}
  >
    {cells.map((cell, index) => (
      <Text
        key={cell}
        fontSize={1}
        lineHeight="snug"
        as="span"
        color="inherit"
        fontFamily="mono"
        textAlign={index === cells.length - 1 ? 'right' : 'left'}
      >
        {cell}
      </Text>
    ))}
  </Box>
)

/** A receipt of raw events, every line of it billable. */
export const LedgerPoster = () => (
  <PosterFrame surface="night" signed>
    <Box
      position="absolute"
      inset="none"
      flexDirection="column"
      justifyContent="between"
      padding={{ base: 'xl', md: '2xl' }}
      rowGap="xl"
    >
      <Box flexDirection="column" rowGap="s">
        <PosterHeader>OCTOBER</PosterHeader>
        <Row cells={['EVENT', 'METER', 'AMOUNT']} dim />
        {ROWS.map((cells) => (
          <Row key={cells[0]} cells={cells} />
        ))}
      </Box>
      <Box flexDirection="column">
        <Heading as="p" size="s" color="inherit" lineHeight="tight">
          Every event
        </Heading>
        <Heading as="p" size="s" color="inherit" lineHeight="tight">
          <Box as="span" opacity={0.5}>
            accounted for
          </Box>
        </Heading>
      </Box>
    </Box>
  </PosterFrame>
)
