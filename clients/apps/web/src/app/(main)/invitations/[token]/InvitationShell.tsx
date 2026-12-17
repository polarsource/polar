import LogoType from '@/components/Brand/logos/LogoType'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

export const InvitationShell = ({
  title,
  description,
  children,
}: {
  title: string
  description: ReactNode
  children?: ReactNode
}) => (
  <Box
    height="100vh"
    width="100%"
    alignItems="center"
    justifyContent="center"
    paddingHorizontal="l"
  >
    <Box
      flexDirection="column"
      alignItems="center"
      rowGap="xl"
      width="100%"
      maxWidth={448}
      padding="3xl"
      borderRadius="xl"
      backgroundColor="background-card"
      textAlign="center"
    >
      <LogoType className="h-10" />
      <Box flexDirection="column" alignItems="center" rowGap="m">
        <Text variant="heading-xs" as="h1" wrap="balance">
          {title}
        </Text>
        <Text color="muted" wrap="pretty">
          {description}
        </Text>
      </Box>
      {children}
    </Box>
  </Box>
)
