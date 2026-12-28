import { WidgetContainer } from '@/components/Widgets/WidgetContainer'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ProductPageProps, useProductStats } from './productData'

export const ProductStats = ({ organization, product }: ProductPageProps) => {
  const stats = useProductStats(organization, product)
  return (
    <Grid
      templateColumns={{
        base: 'minmax(0, 1fr)',
        lg: `repeat(${stats.length}, minmax(0, 1fr))`,
      }}
      overflow="hidden"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      {stats.map(({ label, value }, index) => (
        <Box
          key={label}
          flexDirection="column"
          minWidth={0}
          borderTopWidth={{ base: index === 0 ? 0 : 1, lg: 0 }}
          borderLeftWidth={{ base: 0, lg: index === 0 ? 0 : 1 }}
          borderStyle="solid"
          borderColor="border-primary"
        >
          <WidgetContainer
            title={label}
            className="h-auto"
            headline={
              <Text variant="heading-s" weight="book" tabularNums>
                {value}
              </Text>
            }
          />
        </Box>
      ))}
    </Grid>
  )
}
