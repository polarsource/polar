import { Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  PosterBody,
  PosterFrame,
  PosterHeader,
  PosterHeadline,
  PosterMono,
  PosterRule,
} from './PosterFrame'

const LINES: { value: string; label: string; dim?: boolean }[] = [
  { value: '1,204,318', label: 'TOKENS' },
  { value: '× 0.002', label: 'USD / TOKEN', dim: true },
]

/** The whole of usage billing in one sum. */
export const ArithmeticPoster = () => (
  <PosterFrame surface="snow" signed>
    <PosterBody>
      <PosterHeader />
      <Box flexDirection="column" rowGap="l">
        {LINES.map(({ value, label, dim }) => (
          <Box key={label} flexDirection="column">
            <Heading
              as="p"
              size="s"
              color="inherit"
              fontVariantNumeric="tabular-nums"
            >
              <Box as="span" opacity={dim ? 0.5 : 1}>
                {value}
              </Box>
            </Heading>
            <PosterMono dim>{label}</PosterMono>
          </Box>
        ))}
        <PosterRule />
        <Heading
          as="p"
          size="m"
          color="inherit"
          fontVariantNumeric="tabular-nums"
        >
          $2,408.64
        </Heading>
      </Box>
      <PosterHeadline primary="Usage in" secondary="invoice out" />
    </PosterBody>
  </PosterFrame>
)
