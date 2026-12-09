import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
export const DocsLink = ({ href, label }: { href: string; label: string }) => (
  <a href={href}>
    <Box
      alignItems="center"
      columnGap="xs"
      color={{ base: 'text-primary', hover: 'text-secondary' }}
      transitionProperty="colors"
      transitionDuration="fast"
    >
      <Text fontSize={3} textWrap="pretty" color="inherit">
        {label}
      </Text>
      <ArrowRight size={16} />
    </Box>
  </a>
)
