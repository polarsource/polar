import { Box } from '@polar-sh/orbit/Box'
import { ChevronDown } from '@polar-sh/orbit/icons'

export const ToggleChevron = ({ expanded }: { expanded: boolean }) => (
  <span className="ml-1 inline-block align-middle">
    <Box
      as="span"
      display="block"
      color="text-tertiary"
      transform={expanded ? 'rotate(180deg)' : 'none'}
      transitionProperty="transform"
      transitionDuration="fast"
      ease="standard"
    >
      <ChevronDown size={14} strokeWidth={1.5} aria-hidden className="block" />
    </Box>
  </span>
)

export const Expandable = ({
  expanded,
  id,
  children,
}: {
  expanded: boolean
  id?: string
  children: React.ReactNode
}) => (
  <div
    id={id}
    inert={!expanded}
    className={`grid transition-[grid-template-rows] duration-[120ms] ease-[cubic-bezier(0.2,0,0,1)] motion-reduce:transition-none ${expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}
  >
    <Box
      flexDirection="column"
      minHeight={0}
      overflow="hidden"
      opacity={expanded ? 1 : 0}
      transitionProperty="opacity"
      transitionDuration="fast"
      ease="decelerate"
    >
      {children}
    </Box>
  </div>
)
