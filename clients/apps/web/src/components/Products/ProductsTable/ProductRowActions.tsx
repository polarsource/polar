'use client'

import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { toast } from '@/components/Toast/use-toast'
import { useUpdateProduct } from '@/hooks/queries/products'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Archive, CodeXml, Copy, Pencil } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'

// What a product's row offers beyond opening it: sharing it, and the menu of
// what can be done with it.
export const ProductRowActions = ({
  organization,
  product,
}: {
  organization: schemas['Organization']
  product: schemas['Product']
}) => {
  const router = useRouter()
  const { show, hide, isShown } = useModal()
  const updateProduct = useUpdateProduct(organization)
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const base = `/dashboard/${organization.slug}`

  const archive = async () => {
    try {
      await updateProduct.mutateAsync({
        id: product.id,
        body: { is_archived: true },
      })
      toast({ title: 'Product archived' })
    } catch {
      toast({
        title: 'Error',
        description: 'An error occurred while archiving the product',
      })
    }
  }

  return (
    // The row opens the product; clicks on its actions stay theirs.
    <div
      className="flex items-center gap-x-2"
      onClick={(event) => event.stopPropagation()}
    >
      {!product.is_archived && (
        <Button
          size="sm"
          variant="secondary"
          className="hidden md:inline-flex"
          onClick={() =>
            router.push(
              `${base}/products/checkout-links?productId=${product.id}`,
            )
          }
        >
          Share
        </Button>
      )}
      <ToolbarActionsMenu
        groups={[
          [
            {
              key: 'copy-id',
              label: 'Copy product ID',
              icon: <Copy />,
              onSelect: () => {
                void navigator.clipboard.writeText(product.id)
                toast({ title: 'Product ID copied' })
              },
            },
            {
              key: 'integrate',
              label: 'Integrate checkout',
              icon: <CodeXml />,
              onSelect: () =>
                router.push(
                  `${base}/onboarding/integrate?productId=${product.id}`,
                ),
            },
          ],
          managedAsCode
            ? []
            : [
                ...(product.is_archived
                  ? []
                  : [
                      {
                        key: 'edit',
                        label: 'Edit product',
                        icon: <Pencil />,
                        onSelect: () =>
                          router.push(`${base}/products/${product.id}/edit`),
                      },
                    ]),
                {
                  key: 'duplicate',
                  label: 'Duplicate product',
                  icon: <Copy />,
                  onSelect: () =>
                    router.push(
                      `${base}/products/new?fromProductId=${product.id}`,
                    ),
                },
              ],
          managedAsCode || product.is_archived
            ? []
            : [
                {
                  key: 'archive',
                  label: 'Archive product',
                  icon: <Archive />,
                  onSelect: show,
                },
              ],
        ]}
      />
      <ConfirmModal
        isShown={isShown}
        hide={hide}
        title={`Archive "${product.name}"`}
        description="Are you sure you want to archive this product?"
        onConfirm={archive}
        destructive
        destructiveText="Yes, archive"
      />
    </div>
  )
}
