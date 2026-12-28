import { toast } from '@/components/Toast/use-toast'
import {
  useCustomerPortalCustomer,
  useDeleteCustomerPaymentMethod,
} from '@/hooks/queries/customerPortal'
import type { Client, operations, schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Pill } from '@polar-sh/orbit'
import { EllipsisVertical } from '@polar-sh/orbit/icons'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/atoms/DropdownMenu'
import {
  PaymentMethodDisplay,
  getPaymentMethodCardInfo,
  getPaymentMethodTypeLabel,
} from '../PaymentMethodDisplay'
import { Box } from '@polar-sh/orbit/Box'

type PaymentMethodType =
  operations['customer_portal:customers:list_payment_methods']['responses']['200']['content']['application/json']['items'][number]

const PaymentMethod = ({
  api,
  customer,
  paymentMethod,
  deletable,
}: {
  api: Client
  customer: schemas['CustomerPortalCustomer']
  paymentMethod: PaymentMethodType
  deletable: boolean
}) => {
  const deletePaymentMethod = useDeleteCustomerPaymentMethod(api)
  const { update: updateCustomer } = useCustomerPortalCustomer()
  const isDefault = paymentMethod.id === customer.default_payment_method_id
  const card = getPaymentMethodCardInfo(paymentMethod)
  const methodLabel = `${getPaymentMethodTypeLabel(card?.brand ?? paymentMethod.type)}${card?.last4 ? ` ending in ${card.last4}` : ''}`

  const onDeletePaymentMethod = async () => {
    try {
      await deletePaymentMethod.mutateAsync(paymentMethod.id)
      toast({
        title: 'Payment method deleted',
        description: 'Your payment method has been successfully removed.',
      })
    } catch (error) {
      toast({
        title: 'Failed to delete payment method',
        description:
          error instanceof Error
            ? error.message
            : 'An error occurred while deleting the payment method.',
        variant: 'error',
      })
    }
  }

  const onSetDefaultPaymentMethod = async () => {
    try {
      await updateCustomer.mutateAsync({
        default_payment_method_id: paymentMethod.id,
      })
      toast({
        title: 'Default payment method updated',
        description: 'This payment method is now your default.',
      })
    } catch (error) {
      toast({
        title: 'Failed to update default payment method',
        description:
          error instanceof Error
            ? error.message
            : 'An error occurred while updating the default payment method.',
        variant: 'error',
      })
    }
  }

  return (
    <Box
      as="li"
      display="flex"
      alignItems="center"
      justifyContent="between"
      columnGap="l"
      padding="l"
      borderRadius="l"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor="background-primary"
    >
      <PaymentMethodDisplay type={paymentMethod.type} card={card} />
      <Box alignItems="center" columnGap="l" flexShrink={0}>
        {isDefault && <Pill color="gray">Default</Pill>}
        {!isDefault || deletable ? (
          <DropdownMenu>
            <DropdownMenuTrigger
              asChild
              disabled={
                updateCustomer.isPending || deletePaymentMethod.isPending
              }
            >
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Actions for ${methodLabel}`}
                loading={
                  updateCustomer.isPending || deletePaymentMethod.isPending
                }
              >
                <EllipsisVertical className="size-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {!isDefault && (
                <DropdownMenuItem onClick={onSetDefaultPaymentMethod}>
                  Make default
                </DropdownMenuItem>
              )}
              {deletable && (
                <DropdownMenuItem
                  onClick={onDeletePaymentMethod}
                  className="text-red-500 focus:text-red-500"
                >
                  Delete
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
      </Box>
    </Box>
  )
}

export default PaymentMethod
