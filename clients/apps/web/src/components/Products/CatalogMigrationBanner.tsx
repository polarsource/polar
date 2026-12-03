import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useHasPermission } from '@/hooks/permissions'
import {
  useCatalogMigrationPreview,
  useLatestCatalogMigration,
  useStartCatalogMigration,
} from '@/hooks/queries/catalogs'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const subscriptions = (count: number) =>
  `${count} ${count === 1 ? 'subscription' : 'subscriptions'}`

const Banner = ({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: React.ReactNode
}) => (
  <Box
    flexDirection={{ base: 'column', md: 'row' }}
    alignItems={{ base: 'start', md: 'center' }}
    justifyContent="between"
    columnGap="2xl"
    rowGap="l"
    paddingVertical="l"
    paddingHorizontal="xl"
    borderRadius="l"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <Box flexDirection="column" rowGap="xs" minWidth={0}>
      <Text variant="title">{title}</Text>
      <Text color="muted">{description}</Text>
    </Box>
    {action ? <Box flexShrink={0}>{action}</Box> : null}
  </Box>
)

const PreviewBody = ({
  preview,
}: {
  preview: schemas['CatalogMigrationPreview']
}) => (
  <Box flexDirection="column" rowGap="l">
    <Box
      flexDirection="column"
      borderRadius="m"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      {preview.products.map((product, index) => (
        <Box
          key={product.product_id}
          justifyContent="between"
          columnGap="l"
          paddingVertical="m"
          paddingHorizontal="l"
          borderTopWidth={index === 0 ? 0 : 1}
          borderStyle="solid"
          borderColor="border-secondary"
        >
          <Text truncate>{product.name}</Text>
          <Text color="muted">
            {subscriptions(product.subscriptions_count)}
          </Text>
        </Box>
      ))}
    </Box>
    {preview.skipped_subscriptions_count > 0 ? (
      <Text color="muted">
        {subscriptions(preview.skipped_subscriptions_count)} canceling or with a
        pending change will stay as is.
      </Text>
    ) : null}
  </Box>
)

// On the live version: who is still on older versions, and the way to move them.
export const CatalogMigrationBanner = ({
  organization,
  catalog,
}: {
  organization: schemas['Organization']
  catalog: schemas['Catalog']
}) => {
  const { isShown, show, hide } = useModal()
  const canMigrate = useHasPermission(organization.id, 'sales:manage')
  const { data: latest } = useLatestCatalogMigration(organization.id)
  const running = latest?.status === 'running'
  const { data: preview } = useCatalogMigrationPreview(
    organization.id,
    canMigrate && latest !== undefined && !running,
  )
  const start = useStartCatalogMigration(organization.id)
  const name = catalog.name ?? 'the live version'

  const onConfirm = async () => {
    const { error } = await start.mutateAsync()
    if (error) {
      toast({
        title: 'Could not start the migration',
        description: extractApiErrorMessage(error),
      })
    }
  }

  if (running) {
    return (
      <Banner
        title={`Moving customers to ${name}`}
        description={`${subscriptions(latest.subscriptions_count)} scheduled so far.`}
      />
    )
  }
  if (preview && preview.subscriptions_count > 0) {
    return (
      <>
        <Banner
          title={`${subscriptions(preview.subscriptions_count)} on older versions`}
          description={`Move them to ${name}. Each one switches at its next renewal.`}
          action={<Button onClick={show}>Migrate</Button>}
        />
        <ConfirmModal
          isShown={isShown}
          hide={hide}
          onConfirm={onConfirm}
          title={`Move ${subscriptions(preview.subscriptions_count)} to ${name}?`}
          description="Each subscription switches to the live version of its product at its next renewal, and is billed its price from then on. Unused credits move with it. Customers are not emailed about the change."
          body={<PreviewBody preview={preview} />}
        />
      </>
    )
  }
  if (latest?.catalog_id === catalog.id && latest.subscriptions_count > 0) {
    return (
      <Banner
        title={`${subscriptions(latest.subscriptions_count)} scheduled to move`}
        description={`Each one switches to ${name} at its next renewal.`}
      />
    )
  }
  return null
}
