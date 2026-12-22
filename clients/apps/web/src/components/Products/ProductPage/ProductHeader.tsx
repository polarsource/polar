import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import ProductPriceLabel from '@/components/Products/ProductPriceLabel'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { useDeleteProduct, useUpdateProduct } from '@/hooks/queries'
import { apiErrorToast, extractApiErrorMessage } from '@/utils/api/errors'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Archive,
  ArrowUpRight,
  Copy,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
} from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { type ProductPageProps } from './productData'
import { ProductVersionSelect } from './ProductVersionSelect'

export const ProductPrice = ({ organization, product }: ProductPageProps) => (
  <span className="[&_span]:!text-[1em]">
    <ProductPriceLabel
      product={product}
      currency={organization.default_presentment_currency}
      verbose
    />
  </span>
)

export const ProductHeader = ({ organization, product }: ProductPageProps) => {
  const router = useRouter()
  const safeCopy = useSafeCopy(toast)
  const updateProduct = useUpdateProduct(organization)
  const deleteProduct = useDeleteProduct(organization)
  const archiveModal = useModal()
  const unarchiveModal = useModal()
  const deleteModal = useModal()
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const base = `/dashboard/${organization.slug}`

  const setArchived = async (archived: boolean) => {
    const { error } = await updateProduct.mutateAsync({
      id: product.id,
      body: { is_archived: archived },
    })
    if (error) {
      apiErrorToast(error, toast, {
        title: archived
          ? 'Error Archiving Product'
          : 'Error Unarchiving Product',
      })
      return
    }
    toast({
      title: archived ? 'Product Archived' : 'Product Unarchived',
      description: `Product has been successfully ${archived ? 'archived' : 'unarchived'}`,
    })
    router.refresh()
  }

  const deletePermanently = async () => {
    const { error } = await deleteProduct.mutateAsync(product)
    if (error) {
      toast({
        title: 'Error Deleting Product',
        description: extractApiErrorMessage(error),
      })
      return
    }
    toast({
      title: 'Product Deleted',
      description: 'Product has been permanently deleted',
    })
    router.push(`${base}/products`)
  }

  const editActions =
    managedAsCode || product.is_archived
      ? []
      : [
          {
            key: 'edit',
            label: 'Edit product',
            icon: <Pencil />,
            onSelect: () => router.push(`${base}/products/${product.id}/edit`),
          },
          {
            key: 'duplicate',
            label: 'Duplicate product',
            icon: <Plus />,
            onSelect: () =>
              router.push(`${base}/products/new?fromProductId=${product.id}`),
          },
        ]
  const copyActions = [
    {
      key: 'copy-id',
      label: 'Copy product ID',
      icon: <Copy />,
      onSelect: () =>
        void safeCopy(product.id).then(() =>
          toast({ title: 'Product ID copied' }),
        ),
    },
    ...(product.is_current && !product.is_archived
      ? [
          {
            key: 'integrate',
            label: 'Integrate checkout',
            icon: <ArrowUpRight />,
            onSelect: () =>
              router.push(
                `${base}/onboarding/integrate?productId=${product.id}`,
              ),
          },
        ]
      : []),
  ]
  const manageActions = managedAsCode
    ? []
    : product.is_archived
      ? [
          {
            key: 'unarchive',
            label: 'Unarchive product',
            icon: <RotateCcw />,
            onSelect: unarchiveModal.show,
          },
          ...(product.is_deletable
            ? [
                {
                  key: 'delete',
                  label: 'Delete permanently',
                  icon: <Trash2 />,
                  onSelect: deleteModal.show,
                },
              ]
            : []),
        ]
      : [
          {
            key: 'archive',
            label: 'Archive product',
            icon: <Archive />,
            onSelect: archiveModal.show,
          },
        ]

  return (
    <Box alignItems="start" justifyContent="between" gap="l" paddingBottom="xl">
      <Box flexDirection="column" rowGap="s" minWidth={0}>
        <Box alignItems="center" gap="m" minWidth={0} flexWrap="wrap">
          <Text variant="heading-xxs" as="h1" truncate>
            {product.name}
          </Text>
          {product.is_archived && (
            <Text variant="caption" color="muted">
              Archived
            </Text>
          )}
        </Box>
        <Text color="muted">
          <ProductPrice organization={organization} product={product} />
        </Text>
      </Box>
      <Box alignItems="center" gap="xs" flexShrink={0}>
        <ProductVersionSelect
          organization={organization}
          product={product}
          iconOnly
        />
        <ToolbarActionsMenu
          groups={[editActions, copyActions, manageActions]}
        />
      </Box>
      <ConfirmModal
        title="Archive Product"
        description="Archiving a product will not affect its current customers, only prevent new subscribers and purchases."
        onConfirm={() => setArchived(true)}
        isShown={archiveModal.isShown}
        hide={archiveModal.hide}
        destructiveText="Archive"
        destructive
      />
      <ConfirmModal
        title="Unarchive Product"
        description="Unarchiving this product will make it available for new subscribers and purchases again."
        onConfirm={() => setArchived(false)}
        isShown={unarchiveModal.isShown}
        hide={unarchiveModal.hide}
        destructiveText="Unarchive"
      />
      <ConfirmModal
        title="Delete Product"
        description="This product has never been sold and will be permanently deleted. This action cannot be undone."
        onConfirm={deletePermanently}
        isShown={deleteModal.isShown}
        hide={deleteModal.hide}
        confirmPrompt={product.name}
        destructiveText="Delete"
        destructive
      />
    </Box>
  )
}
