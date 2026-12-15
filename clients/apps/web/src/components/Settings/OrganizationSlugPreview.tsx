import { useOrganizationSlugAvailability } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const EMAIL_FROM_NAME = 'Polar'
const EMAIL_FROM_DOMAIN = 'notifications.polar.sh'
const INVOICES_NAME = 'Polar Software, Inc.'

export const SlugPreviewGrid = ({
  name,
  slug,
  preview,
}: {
  name: string | null
  slug: string
  preview: schemas['OrganizationSlugPreview']
}) => {
  const displayName = name?.trim() || slug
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
    { label: 'Invoice sender', value: `${displayName} via ${INVOICES_NAME}` },
    {
      label: 'Email sender',
      value: `${displayName} (via ${EMAIL_FROM_NAME}) <${slug}@${EMAIL_FROM_DOMAIN}>`,
    },
  ]

  return (
    <Grid templateColumns="auto 1fr" columnGap="xl" rowGap="s">
      {rows.map(({ label, value, monospace }) => (
        <Box key={label} display="contents">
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

export const OrganizationSlugPreview = ({
  name,
  slug,
}: {
  name: string | null
  slug: string
}) => {
  const { data } = useOrganizationSlugAvailability(slug)

  if (!data?.preview) {
    return null
  }

  return <SlugPreviewGrid name={name} slug={slug} preview={data.preview} />
}
