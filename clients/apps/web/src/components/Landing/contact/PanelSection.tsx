import { ChapterHeadline } from '@/components/Landing/Chapter'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

interface PanelSectionProps {
  title: string
  subtitle: string
  children: ReactNode
}

export const PanelSection = ({
  title,
  subtitle,
  children,
}: PanelSectionProps) => (
  <Box
    as="section"
    width="100%"
    paddingVertical={{ base: '3xl', md: '4xl' }}
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <Grid
      width="100%"
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: '2xl', lg: 'l' }}
    >
      <Box display="block" maxWidth="28rem">
        <ChapterHeadline title={title} subtitle={subtitle} />
      </Box>
      <Box flexDirection="column" rowGap="l">
        {children}
      </Box>
    </Grid>
  </Box>
)

interface ActionCardProps {
  title: string
  description: ReactNode
  action: ReactNode
}

export const ActionCard = ({ title, description, action }: ActionCardProps) => (
  <Box
    flexDirection="column"
    alignItems="start"
    rowGap="l"
    padding={{ base: 'xl', md: '2xl' }}
    backgroundColor="background-secondary"
  >
    <Box flexDirection="column" rowGap="s">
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
