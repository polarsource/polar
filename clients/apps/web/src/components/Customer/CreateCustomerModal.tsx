import revalidate from '@/app/actions'
import { useCreateCustomer } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { toast } from '../Toast/use-toast'
import {
  CustomerFormModal,
  type CustomerFormPayload,
} from './CustomerFormModal'

export const CreateCustomerModal = ({
  organization,
  onClose,
}: {
  organization: schemas['Organization']
  onClose: () => void
}) => {
  const createCustomer = useCreateCustomer(organization.id)

  const handleSubmit = async (payload: CustomerFormPayload) => {
    const { data: customer, error } = await createCustomer.mutateAsync({
      ...payload,
      type: 'individual',
      email: payload.email ?? '',
      organization_id: organization.id,
    })
    if (error) {
      return error.detail
    }
    toast({
      title: 'Customer created',
      description: `Customer ${customer.email ?? customer.name ?? 'customer'} created successfully`,
    })
    revalidate(`customer:${customer.id}`)
    onClose()
  }

  return (
    <CustomerFormModal
      title="Create customer"
      submitLabel="Create customer"
      organizationId={organization.id}
      onSubmit={handleSubmit}
      onClose={onClose}
    />
  )
}
