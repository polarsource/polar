import { Box } from "@polar-sh/orbit/Box";
import { Text } from "@polar-sh/orbit";

const CheckoutFallback = ({
  title,
  description,
  digest,
}: {
  title: string;
  description: string;
  digest?: string;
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
    <Text variant="heading-xs" as="h1" align="center">
      {title}
    </Text>
    <Text color="muted" align="center">
      {description}
    </Text>
    {digest && (
      <Text variant="caption" color="muted" align="center">
        {digest}
      </Text>
    )}
  </Box>
);

export default CheckoutFallback;
