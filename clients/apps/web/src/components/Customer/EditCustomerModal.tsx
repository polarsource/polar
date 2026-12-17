import { useUpdateCustomer } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { isValidationError } from '@polar-sh/client'
import { useRouter } from 'next/navigation'
import { toast } from '../Toast/use-toast'
import {
  CustomerFormModal,
  type CustomerFormCustomer,
  type CustomerFormPayload,
} from './CustomerFormModal'

export const EditCustomerModal = ({
  customer,
  onClose,
}: {
  customer: CustomerFormCustomer
  onClose: () => void
}) => {
  const router = useRouter()
  const updateCustomer = useUpdateCustomer(
    customer.id,
    customer.organization_id,
  )
  const customerLabel = customer.email ?? customer.name ?? 'customer'

  const handleSubmit = async (payload: CustomerFormPayload) => {
    const { error } = await updateCustomer.mutateAsync(payload)
    if (error) {
      if (isValidationError(error.detail)) {
        return error.detail
      }
      toast({
        title: 'Customer update failed',
        description: `Error updating customer ${customerLabel}: ${extractApiErrorMessage(error)}`,
      })
      return
    }
    toast({
      title: 'Customer updated',
      description: `Customer ${customerLabel} updated successfully`,
    })
    router.refresh()
    onClose()
  }

  return (
    <CustomerFormModal
      title="Edit customer"
      submitLabel="Save customer"
      organizationId={customer.organization_id}
      customer={customer}
      onSubmit={handleSubmit}
      onClose={onClose}
    />
  )
}
