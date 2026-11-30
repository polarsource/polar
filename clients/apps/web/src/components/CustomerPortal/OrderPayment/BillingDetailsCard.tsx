import { useCustomerOrderUpdate } from '@/hooks/queries/customerPortal'
import { setValidationErrors } from '@/utils/api/errors'
import { formatCountry } from '@/utils/formatters'
import { type Client, type schemas } from '@polar-sh/client'
import { Alert, Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  FormControl,
  FormItem,
  FormLabel,
} from '@polar-sh/ui/components/ui/form'
import { FIXED_STATE_OPTIONS } from '@polar-sh/ui/lib/states'
import { useState } from 'react'
import { useFormContext } from 'react-hook-form'
import {
  BillingDetailsFields,
  type CustomerPortalCustomerUpdate,
  getBillingDetailsValues,
  hasCompleteBillingAddress,
} from '../BillingDetailsFields'
import { PortalSection, PortalText } from '../PortalPrimitives'
import { OrderPaymentCard } from './OrderPaymentCard'

const formatState = (country: string, state: string) =>
  FIXED_STATE_OPTIONS[country]?.[state] ?? state.replace(`${country}-`, '')

const getBillingDetailsLines = (
  order: schemas['CustomerOrder'],
  customer: schemas['CustomerPortalCustomer'],
) => {
  const address = order.billing_address
  const name = order.billing_name || customer.name
  if (!address) {
    return name ? [name] : []
  }
  return [
    name,
    address.line1,
    address.line2,
    [address.postal_code, address.city].filter(Boolean).join(' '),
    [
      address.state ? formatState(address.country, address.state) : null,
      formatCountry(address.country),
    ]
      .filter(Boolean)
      .join(', '),
    order.tax_id ? order.tax_id[0] : null,
  ].filter((line): line is string => !!line)
}

export const BillingDetailsCard = ({
  api,
  order,
  customer,
  editing,
  onEditingChange,
  onOrderUpdated,
  disabled,
}: {
  api: Client
  order: schemas['CustomerOrder']
  customer: schemas['CustomerPortalCustomer']
  editing: boolean
  onEditingChange: (editing: boolean) => void
  onOrderUpdated: (order: schemas['CustomerOrder']) => void
  disabled?: boolean
}) => {
  const { handleSubmit, setError, reset } =
    useFormContext<CustomerPortalCustomerUpdate>()
  const updateOrder = useCustomerOrderUpdate(api)
  const [saveError, setSaveError] = useState(false)
  const isComplete = hasCompleteBillingAddress(order.billing_address)
  // A finalized order's tax ID and tax address fields are on its invoice and can't change
  const taxDetailsEditable = order.status === 'draft'

  const onSave = handleSubmit(async (data) => {
    setSaveError(false)
    const { data: updated, error } = await updateOrder
      .mutateAsync({
        id: order.id,
        body: {
          billing_name: data.billing_name,
          billing_address: data.billing_address ?? undefined,
          ...(taxDetailsEditable ? { tax_id: data.tax_id } : {}),
        },
      })
      .catch(() => ({ data: undefined, error: undefined }))
    if (!updated) {
      if (error && 'detail' in error && Array.isArray(error.detail)) {
        setValidationErrors(error.detail, setError)
      } else {
        setSaveError(true)
      }
      return
    }
    onOrderUpdated(updated)
    reset(getBillingDetailsValues({ ...updated, name: customer.name }))
    if (hasCompleteBillingAddress(updated.billing_address)) {
      onEditingChange(false)
    }
  })

  const onCancel = () => {
    reset(getBillingDetailsValues({ ...order, name: customer.name }))
    setSaveError(false)
    onEditingChange(false)
  }

  const actions = !editing ? (
    <Button
      variant="secondary"
      size="sm"
      onClick={() => onEditingChange(true)}
      disabled={disabled}
    >
      Edit billing details
    </Button>
  ) : isComplete ? (
    <Button
      variant="secondary"
      size="sm"
      onClick={onCancel}
      disabled={disabled}
    >
      Cancel
    </Button>
  ) : null

  return (
    <OrderPaymentCard>
      <PortalSection title="Billing details" actions={actions}>
        {editing ? (
          <Box as="form" onSubmit={onSave} flexDirection="column" rowGap="l">
            <FormItem>
              <FormLabel>Email</FormLabel>
              <FormControl>
                <Input
                  type="email"
                  value={customer.email ?? ''}
                  disabled
                  className="bg-white shadow-xs"
                />
              </FormControl>
            </FormItem>
            <BillingDetailsFields
              customer={order}
              taxDetailsEditable={taxDetailsEditable}
            />
            {saveError && (
              <Alert
                variant="danger"
                title="Your billing details could not be saved. Try again."
              />
            )}
            <Box justifyContent="end">
              <Button
                type="submit"
                loading={updateOrder.isPending}
                disabled={disabled}
              >
                Update billing details
              </Button>
            </Box>
          </Box>
        ) : (
          <Box flexDirection="column" rowGap="xs">
            {getBillingDetailsLines(order, customer).map((line) => (
              <PortalText key={line} block className="text-sm">
                {line}
              </PortalText>
            ))}
          </Box>
        )}
      </PortalSection>
    </OrderPaymentCard>
  )
}
