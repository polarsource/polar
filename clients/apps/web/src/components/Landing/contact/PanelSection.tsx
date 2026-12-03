import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

interface PanelSectionProps {
  title: string
  description?: ReactNode
  children: ReactNode
}

export const PanelSection = ({
  title,
  description,
  children,
}: PanelSectionProps) => (
  <Box
    as="section"
    display="grid"
    gridTemplateColumns={{ base: '1fr', md: '1fr 2fr' }}
    gap={{ base: 'l', md: '3xl' }}
  >
    <Box flexDirection="column" rowGap="s">
      <Text variant="heading-xs" as="h2" wrap="balance">
        {title}
      </Text>
      {description && (
        <Text variant="body" color="muted" wrap="pretty">
          {description}
        </Text>
      )}
    </Box>
    <Box flexDirection="column" rowGap="l">
      {children}
    </Box>
  </Box>
)

interface ActionCardProps {
  title: string
  description: ReactNode
  action: ReactNode
}

export const ActionCard = ({ title, description, action }: ActionCardProps) => (
  <Box
    flexDirection={{ base: 'column', md: 'row' }}
    alignItems={{ base: 'start', md: 'center' }}
    justifyContent="between"
    gap="l"
    padding="xl"
    borderRadius="l"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    backgroundColor="background-card"
  >
    <Box flexDirection="column" rowGap="xs" maxWidth="32rem">
      <Text variant="heading-xxs" as="h3">
        {title}
      </Text>
      <Text variant="body" color="muted" wrap="pretty">
        {description}
      </Text>
    </Box>
    {action}
  </Box>
)
