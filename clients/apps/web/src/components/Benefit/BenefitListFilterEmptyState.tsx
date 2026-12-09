import { Box } from '@polar-sh/orbit/Box'
import { Button, Text } from '@polar-sh/orbit'

export const BenefitListFilterEmptyState = ({
  onClearFilters,
}: {
  onClearFilters: () => void
}) => {
  return (
    <Box
      flexDirection="column"
      alignItems="center"
      justifyContent="center"
      gap="m"
      paddingVertical="2xl"
      paddingHorizontal="xl"
      textAlign="center"
    >
      <Box flexDirection="column" gap="xs">
        <Text>No benefits found</Text>
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          No benefits match your search or filter.
        </Text>
      </Box>
      <Button variant="secondary" size="sm" onClick={onClearFilters}>
        Clear filters
      </Button>
    </Box>
  )
}
