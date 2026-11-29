import { formatCountry } from '@/utils/formatters'
import { type schemas } from '@polar-sh/client'
import { Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  FormControl,
  FormItem,
  FormLabel,
} from '@polar-sh/ui/components/ui/form'
import { FIXED_STATE_OPTIONS } from '@polar-sh/ui/lib/states'
import { BillingDetailsFields } from '../BillingDetailsFields'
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
  order,
  customer,
  taxIdEditable,
  editing,
  onEdit,
  onCancel,
  onSave,
  saving,
  disabled,
}: {
  order: schemas['CustomerOrder']
  customer: schemas['CustomerPortalCustomer']
  taxIdEditable: boolean
  editing: boolean
  onEdit?: () => void
  onCancel?: () => void
  onSave?: () => void
  saving?: boolean
  disabled?: boolean
}) => (
  <OrderPaymentCard>
    <PortalSection
      title="Billing details"
      actions={
        editing ? (
          onCancel ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={onCancel}
              disabled={disabled}
            >
              Cancel
            </Button>
          ) : null
        ) : onEdit ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={onEdit}
            disabled={disabled}
          >
            Edit billing details
          </Button>
        ) : null
      }
    >
      {editing ? (
        <Box flexDirection="column" rowGap="l">
          <FormItem>
            <FormLabel>Email</FormLabel>
            <FormControl>
              <Input
                type="email"
                value={customer.email ?? ''}
                disabled
                readOnly
                className="bg-white shadow-xs"
              />
            </FormControl>
          </FormItem>
          <BillingDetailsFields taxIdEditable={taxIdEditable} />
          {onSave && (
            <Box justifyContent="end">
              <Button onClick={onSave} loading={saving} disabled={disabled}>
                Update billing details
              </Button>
            </Box>
          )}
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
