import { Box } from '@polar-sh/orbit/Box'
import { Text, Heading } from '@polar-sh/orbit'
import { type ReactNode } from 'react'

// Small visible swatch used inside layout demos so flex/grid behavior is legible.
function Tile({ children }: { children: ReactNode }) {
  return (
    <Box
      alignItems="center"
      justifyContent="center"
      paddingVertical="m"
      paddingHorizontal="l"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor="background-secondary"
    >
      <Text fontSize={1} lineHeight="snug" fontWeight="medium">
        {children}
      </Text>
    </Box>
  )
}

export function StackDemo() {
  return (
    <Box flexDirection="column" rowGap="m" width="100%" maxWidth={280}>
      <Tile>First</Tile>
      <Tile>Second</Tile>
      <Tile>Third</Tile>
    </Box>
  )
}

export function RowDemo() {
  return (
    <Box alignItems="center" columnGap="m">
      <Tile>One</Tile>
      <Tile>Two</Tile>
      <Tile>Three</Tile>
    </Box>
  )
}

export function CardDemo() {
  return (
    <Box
      borderRadius="l"
      backgroundColor="background-card"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      padding="xl"
      flexDirection="column"
      rowGap="m"
      maxWidth={320}
    >
      <Heading level={4} size="xxs">
        Card surface
      </Heading>
      <Text>Radius, background, border and padding composed from tokens.</Text>
    </Box>
  )
}

export function PolymorphismDemo() {
  return (
    <Box flexDirection="column" rowGap="m" width="100%" maxWidth={320}>
      <Box as="nav" alignItems="center" columnGap="m">
        <Text fontSize={1} lineHeight="snug" fontWeight="medium">
          Home
        </Text>
        <Text fontSize={1} lineHeight="snug" fontWeight="medium">
          Docs
        </Text>
        <Text fontSize={1} lineHeight="snug" fontWeight="medium">
          Pricing
        </Text>
      </Box>
      <Box as="ul" flexDirection="column" rowGap="s">
        <Box as="li">
          <Text>List item rendered as li</Text>
        </Box>
        <Box as="li">
          <Text>Keeps native list-item display</Text>
        </Box>
      </Box>
    </Box>
  )
}

export function InteractiveDemo() {
  return (
    <Box
      borderRadius="l"
      backgroundColor={{
        base: 'background-card',
        hover: 'background-secondary',
      }}
      boxShadow={{ base: 's', hover: 'm' }}
      transform={{ hover: 'translateY(-2px)' }}
      transitionProperty="common"
      transitionDuration="fast"
      ease="decelerate"
      cursor={{ hover: 'pointer' }}
      padding="xl"
      flexDirection="column"
      rowGap="xs"
      maxWidth={320}
    >
      <Heading level={4} size="xxs">
        Hover me
      </Heading>
      <Text>Pseudo-state props animate background, shadow and transform.</Text>
    </Box>
  )
}
