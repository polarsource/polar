import { Box } from '@polar-sh/orbit/Box'
import { Text, Heading } from '@polar-sh/orbit'

const CheckoutFallback = ({
  title,
  description,
  digest,
}: {
  title: string
  description: string
  digest?: string
}) => (
  <Box
    as="main"
    minHeight="100vh"
    flexDirection="column"
    alignItems="center"
    justifyContent="center"
    rowGap="s"
    padding="xl"
    backgroundColor="background-primary"
  >
    <Heading level={1} size="xs" textAlign="center">
      {title}
    </Heading>
    <Text color="text-secondary" textAlign="center">
      {description}
    </Text>
    {digest && (
      <Text
        fontSize={1}
        lineHeight="snug"
        color="text-secondary"
        textAlign="center"
      >
        {digest}
      </Text>
    )}
  </Box>
)

export default CheckoutFallback
