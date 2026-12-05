'use client'

import { useModal } from '@/components/Modal/useModal'
import { useHasPermission } from '@/hooks/permissions'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal } from '@polar-sh/orbit'
import { AddSubscriptionModal } from './AddSubscriptionModal'

export const AddSubscriptionButton = ({
  organization,
  customer,
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
}) => {
  const { show, hide, isShown } = useModal()
  const canManageCustomers = useHasPermission(
    organization.id,
    'customers:manage',
  )

  if (!canManageCustomers) return null

  return (
    <>
      <Button size="sm" onClick={show}>
        Add subscription
      </Button>
      <InlineModal
        isShown={isShown}
        hide={hide}
        modalContent={
          <AddSubscriptionModal
            organization={organization}
            customer={customer}
            onClose={hide}
          />
        }
      />
    </>
  )
}
