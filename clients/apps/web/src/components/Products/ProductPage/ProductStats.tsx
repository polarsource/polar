import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ProductPageProps, useProductStats } from './productData'

export const ProductStats = ({ organization, product }: ProductPageProps) => {
  const stats = useProductStats(organization, product)
  return (
    <Grid
      templateColumns={{
        base: 'repeat(2, minmax(0, 1fr))',
        md: `repeat(${stats.length}, minmax(0, 1fr))`,
      }}
      rowGap="l"
      paddingVertical="l"
      borderTopWidth={1}
      borderBottomWidth={1}
      borderStyle="solid"
      borderColor="border-secondary"
    >
      {stats.map(({ label, value }, index) => (
        <Box
          key={label}
          flexDirection="column"
          rowGap="xs"
          minWidth={0}
          paddingLeft={{
            base: index % 2 === 0 ? 'm' : 'l',
            md: index === 0 ? 'm' : 'l',
          }}
          borderLeftWidth={{
            base: index % 2 === 0 ? 0 : 1,
            md: index === 0 ? 0 : 1,
          }}
          borderStyle="solid"
          borderColor="border-secondary"
        >
          <Text color="muted" truncate>
            {label}
          </Text>
          <Text variant="heading-xxs" as="p" tabularNums>
            {value}
          </Text>
        </Box>
      ))}
    </Grid>
  )
}
