import type { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { format } from 'date-fns'
import { getPresetDiscountStatus } from './presetDiscount'

const formatDate = (date: Date) => format(date, 'MMM d, yyyy, h:mm a')

const WITHOUT_DISCOUNT =
  'New checkouts from this link start without a discount.'

interface PresetDiscountStatusAlertProps {
  discount: schemas['Discount']
  products: Pick<schemas['Product'], 'id' | 'name'>[]
}

export const PresetDiscountStatusAlert = ({
  discount,
  products,
}: PresetDiscountStatusAlertProps) => {
  const status = getPresetDiscountStatus(discount, products)

  switch (status.kind) {
    case 'expired':
      return (
        <Alert
          variant="warning"
          title={`This discount expired on ${formatDate(status.endsAt)}`}
          description={WITHOUT_DISCOUNT}
        />
      )
    case 'max_redemptions_reached':
      return (
        <Alert
          variant="warning"
          title={`This discount reached its limit of ${status.maxRedemptions} redemptions`}
          description={WITHOUT_DISCOUNT}
        />
      )
    case 'no_applicable_product':
      return (
        <Alert
          variant="warning"
          title="This discount doesn't apply to any of the selected products"
          description={WITHOUT_DISCOUNT}
        />
      )
    case 'some_products_not_applicable':
      return (
        <Alert
          variant="warning"
          title="This discount doesn't apply to every selected product"
          description={`Checkouts for ${status.products
            .map(({ name }) => name)
            .join(', ')} start without a discount.`}
        />
      )
    case 'not_started':
      return (
        <Alert
          variant="info"
          title={`This discount starts on ${formatDate(status.startsAt)}`}
          description="Until then, new checkouts from this link start without a discount."
        />
      )
    case 'active': {
      const limits = [
        status.endsAt && `Applies until ${formatDate(status.endsAt)}.`,
        status.remainingRedemptions !== null &&
          `${status.remainingRedemptions} of ${discount.max_redemptions} redemptions left.`,
      ].filter(Boolean)
      if (limits.length === 0) {
        return null
      }
      return (
        <Text variant="caption" color="muted">
          {limits.join(' ')}
        </Text>
      )
    }
  }
}
