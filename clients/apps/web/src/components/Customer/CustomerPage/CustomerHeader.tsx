'use client'

import { AddCreditsModal } from '@/components/Customer/AddCredits/AddCreditsModal'
import { EditCustomerModal } from '@/components/Customer/EditCustomerModal'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { useHasPermission } from '@/hooks/permissions'
import { useDeleteCustomer } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { api } from '@/utils/client'
import { usePushRouteWithoutCache } from '@/utils/router'
import { schemas } from '@polar-sh/client'
import { InlineModal } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  ArrowUpRight,
  Copy,
  MessageCircle,
  Pencil,
  Plus,
  Trash2,
} from '@polar-sh/orbit/icons'
import { useCallback } from 'react'

interface CustomerHeaderProps {
  customer: schemas['Customer']
  organization: schemas['Organization']
}

export const CustomerHeader = ({
  customer,
  organization,
}: CustomerHeaderProps) => {
  const pushRouteWithoutCache = usePushRouteWithoutCache()
  const {
    show: showEditCustomerModal,
    hide: hideEditCustomerModal,
    isShown: isEditCustomerModalOpen,
  } = useModal()

  const {
    show: showDeleteCustomerModal,
    hide: hideDeleteCustomerModal,
    isShown: isDeleteCustomerModalShown,
  } = useModal()
  const {
    show: showAddCreditsModal,
    hide: hideAddCreditsModal,
    isShown: isAddCreditsModalShown,
  } = useModal()
  const safeCopy = useSafeCopy(toast)
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )
  const createCustomerSession = useCallback(async () => {
    let memberId: string | undefined
    if (customer.type === 'team') {
      const { data: membersData } = await api.GET(
        '/v1/customers/{id}/members',
        {
          params: {
            path: { id: customer.id },
            query: { role: 'owner', limit: 1 },
          },
        },
      )
      const ownerMember = membersData?.items?.[0]
      if (!ownerMember) {
        toast({
          title: 'Error',
          description: 'No owner member found for this team customer.',
        })
        return
      }
      memberId = ownerMember.id
    }

    const { data: session, error } = await api.POST('/v1/customer-sessions/', {
      body: {
        customer_id: customer.id,
        ...(memberId ? { member_id: memberId } : {}),
      },
    })

    if (error) {
      toast({
        title: 'Error',
        description: `An error occurred while creating the customer portal link. Please try again later.`,
      })

      return
    }

    await safeCopy(session.customer_portal_url)
    toast({
      title: 'Copied To Clipboard',
      description: `Customer Portal Link was copied to clipboard`,
    })
  }, [safeCopy, customer])

  const deleteCustomer = useDeleteCustomer(
    customer.id,
    customer.organization_id,
  )

  const onDeleteCustomer = useCallback(async () => {
    deleteCustomer.mutateAsync().then((response) => {
      if (response.error) {
        toast({
          title: 'Delete Customer Failed',
          description: `Error deleting customer ${customer.email ?? customer.name ?? 'customer'}: ${extractApiErrorMessage(response.error)}`,
        })
        return
      }
      toast({
        title: 'Customer Deleted',
        description: `Customer ${customer.email ?? customer.name ?? 'customer'} deleted successfully`,
      })

      pushRouteWithoutCache(`/dashboard/${organization.slug}/customers`)
    })
  }, [
    deleteCustomer,
    customer.email,
    customer.name,
    pushRouteWithoutCache,
    organization.slug,
  ])

  return (
    <Box columnGap="s">
      <ToolbarActionsMenu
        groups={[
          canManageCustomers
            ? [
                {
                  key: 'edit',
                  label: 'Edit customer',
                  icon: <Pencil />,
                  onSelect: showEditCustomerModal,
                },
                {
                  key: 'credits',
                  label: 'Add credits',
                  icon: <Plus />,
                  onSelect: showAddCreditsModal,
                },
              ]
            : [],
          [
            ...(canManageCustomers
              ? [
                  {
                    key: 'portal',
                    label: 'Copy portal link',
                    icon: <ArrowUpRight />,
                    onSelect: () => void createCustomerSession(),
                  },
                ]
              : []),
            {
              key: 'copy-id',
              label: 'Copy customer ID',
              icon: <Copy />,
              onSelect: () =>
                void safeCopy(customer.id).then(() =>
                  toast({ title: 'Customer ID copied' }),
                ),
            },
            ...(customer.email
              ? [
                  {
                    key: 'contact',
                    label: 'Send email',
                    icon: <MessageCircle />,
                    onSelect: () => {
                      window.location.href = `mailto:${customer.email}`
                    },
                  },
                ]
              : []),
          ],
          canManageCustomers
            ? [
                {
                  key: 'delete',
                  label: 'Delete customer',
                  icon: <Trash2 />,
                  onSelect: showDeleteCustomerModal,
                },
              ]
            : [],
        ]}
      />
      <InlineModal
        isShown={isEditCustomerModalOpen}
        hide={hideEditCustomerModal}
        modalContent={
          <EditCustomerModal
            customer={customer}
            onClose={hideEditCustomerModal}
          />
        }
      />
      <InlineModal
        isShown={isAddCreditsModalShown}
        hide={hideAddCreditsModal}
        modalContent={
          <AddCreditsModal
            organization={organization}
            customer={customer}
            onClose={hideAddCreditsModal}
          />
        }
      />
      <ConfirmModal
        isShown={isDeleteCustomerModalShown}
        hide={hideDeleteCustomerModal}
        title={`Delete Customer "${customer.email ?? customer.name ?? 'customer'}"?`}
        body={
          <div className="text-sm leading-relaxed">
            <Box flexDirection="column" rowGap="s" color="text-secondary">
              <p>This action cannot be undone and will immediately:</p>
              <ol className="list-inside list-disc pl-4">
                <li>Cancel any active subscriptions for the customer</li>
                <li>Revoke all their benefits</li>
                <li>Clear any external_id</li>
              </ol>

              <p>
                However, their information will still be retained for historic
                orders and subscriptions.
              </p>
            </Box>
          </div>
        }
        onConfirm={onDeleteCustomer}
        confirmPrompt={customer.email ?? customer.name ?? ''}
        destructiveText="Delete"
        destructive
      />
    </Box>
  )
}
