import { Box } from '@polar-sh/orbit/Box'
import { Text, Heading } from '@polar-sh/orbit'
import { type ReactNode } from 'react'
import { SourceLink } from './SourceLink'

export function PageHeader({
  eyebrow,
  title,
  description,
}: {
  eyebrow?: string
  title: string
  description?: ReactNode
}) {
  return (
    <Box
      as="header"
      flexDirection="column"
      rowGap="xl"
      paddingBottom="xl"
      marginBottom="2xl"
      borderBottomWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      {eyebrow && (
        <Text fontSize={1} lineHeight="snug" fontWeight="medium">
          {eyebrow}
        </Text>
      )}
      <Box
        alignItems="center"
        justifyContent="between"
        columnGap="l"
        flexWrap="wrap"
        rowGap="m"
      >
        <Heading level={1} size="s">
          {title}
        </Heading>
        <SourceLink />
      </Box>
      {description && (
        <Heading level={6} size="xxs" color="text-secondary">
          {description}
        </Heading>
      )}
    </Box>
  )
}
