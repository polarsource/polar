import { schemas } from '@polar-sh/client'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

export const SlugPreviewGrid = ({
  preview,
}: {
  preview: schemas['OrganizationSlugPreview']
}) => {
  const rows = [
    { label: 'Customer Portal URL', value: preview.customer_portal_url },
    {
      label: 'Card statement descriptor',
      value: preview.statement_descriptor,
      monospace: true,
    },
    {
      label: 'Invoice number',
      value: `${preview.invoice_prefix}-CUSTOMER-0001`,
    },
    { label: 'Invoice sender', value: preview.invoice_sender_name },
    {
      label: 'Email sender',
      value: `${preview.email_sender_name} <${preview.email_sender_address}>`,
    },
  ]

  return (
    <Grid
      templateColumns={{ base: '1fr', sm: 'auto 1fr' }}
      columnGap="xl"
      rowGap={{ base: 'm', sm: 's' }}
    >
      {rows.map(({ label, value, monospace }) => (
        <Box
          key={label}
          display={{ base: 'flex', sm: 'contents' }}
          flexDirection="column"
          rowGap="xs"
        >
          <Text variant="caption" color="muted">
            {label}
          </Text>
          <Box minWidth={0} overflowWrap="anywhere">
            <Text variant="caption" monospace={monospace}>
              {value}
            </Text>
          </Box>
        </Box>
      ))}
    </Grid>
  )
}

export const SlugPreviewCard = ({
  preview,
  dimmed,
  title = 'Preview',
  description = 'How your customers will see you',
}: {
  preview: schemas['OrganizationSlugPreview']
  dimmed: boolean
  title?: string
  description?: string
}) => (
  <Box
    flexDirection="column"
    rowGap="l"
    padding="l"
    borderRadius="l"
    backgroundColor="background-secondary"
  >
    <Box flexDirection="column" rowGap="xs">
      <span className="text-sm font-medium">{title}</span>
      <span className="dark:text-polar-500 text-sm text-gray-500">
        {description}
      </span>
    </Box>
    <Box
      flexDirection="column"
      opacity={dimmed ? 0.5 : 1}
      transitionProperty="opacity"
      transitionDuration="fast"
    >
      <SlugPreviewGrid preview={preview} />
    </Box>
  </Box>
)
