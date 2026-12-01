'use client'

import { CheckoutLinkPage } from '@/components/CheckoutLinks/CheckoutLinkPage'
import {
  DashboardHeader,
  DashboardPageContent,
} from '@/components/Layout/DashboardHeader'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useHasPermission } from '@/hooks/permissions'
import { useDeleteCheckoutLink } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { permissionDeniedMessage } from '@/utils/permissions'
import { usePushRouteWithoutCache } from '@/utils/router'
import { Trash } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import React from 'react'

interface ClientPageProps {
  organization: schemas['Organization']
  checkoutLink: schemas['CheckoutLink']
}

const ClientPage: React.FC<ClientPageProps> = ({
  organization,
  checkoutLink,
}) => {
  const pushRouteWithoutCache = usePushRouteWithoutCache()
  const title =
    (checkoutLink.label?.length ?? 0) > 0 ? checkoutLink.label : 'Untitled'
  const canManageProducts = useHasPermission(organization.id, 'products:manage')

  const { mutateAsync: deleteCheckoutLink } = useDeleteCheckoutLink()

  const {
    isShown: isDeleteModalShown,
    show: showDeleteModal,
    hide: hideDeleteModal,
  } = useModal()

  const onDelete = async () => {
    await deleteCheckoutLink(checkoutLink).then(({ error }) => {
      if (error) {
        toast({
          title: 'Checkout Link Deletion Failed',
          description: `Error deleting checkout link: ${extractApiErrorMessage(error)}`,
        })
        return
      }

      toast({
        title: 'Checkout Link Deleted',
        description: `${
          checkoutLink?.label ? checkoutLink.label : 'Unlabeled'
        } Checkout Link was deleted successfully`,
      })

      pushRouteWithoutCache(
        `/dashboard/${organization.slug}/products/checkout-links`,
      )
    })
  }

  return (
    <Box flexDirection="column" width="100%" paddingBottom="3xl">
      <DashboardHeader
        parents={[
          {
            label: 'Checkout Links',
            href: `/dashboard/${organization.slug}/products/checkout-links`,
          },
        ]}
        title={title}
        menu={[
          [
            {
              key: 'delete',
              label: 'Delete checkout link',
              icon: <Trash />,
              onSelect: () => {
                if (!canManageProducts) {
                  toast({
                    title: 'Restricted access',
                    description: permissionDeniedMessage('products:manage'),
                  })
                  return
                }
                showDeleteModal()
              },
            },
          ],
        ]}
      />
      <DashboardPageContent narrow>
        <Box flexDirection="column" rowGap="2xl" paddingTop="2xl">
          <Text as="h1" variant="heading-xxs">
            {title}
          </Text>
          <CheckoutLinkPage checkoutLink={checkoutLink} />
        </Box>
      </DashboardPageContent>
      <ConfirmModal
        title="Confirm Deletion of Checkout Link"
        description="It will cause 404 responses in case the link is still in use anywhere."
        onConfirm={onDelete}
        isShown={isDeleteModalShown}
        hide={hideDeleteModal}
        confirmPrompt={checkoutLink.label ?? ''}
        destructiveText="Delete"
        destructive
      />
    </Box>
  )
}

export default ClientPage
