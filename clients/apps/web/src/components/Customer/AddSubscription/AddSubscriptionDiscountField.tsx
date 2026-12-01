'use client'

import { isDiscountApplicableToProduct } from '@/components/Subscriptions/utils'
import { useDiscounts } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { X as XIcon } from '@polar-sh/orbit/icons'
import { Combobox } from '@polar-sh/ui/components/atoms/Combobox'
import {
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useState } from 'react'
import { Control } from 'react-hook-form'
import { AddSubscriptionForm } from './AddSubscriptionModal'

const isFullForeverDiscount = (discount: schemas['Discount']) =>
  'basis_points' in discount &&
  discount.basis_points === 10_000 &&
  discount.duration === 'forever'

export const AddSubscriptionDiscountField = ({
  control,
  organizationId,
  productId,
  required,
}: {
  control: Control<AddSubscriptionForm>
  organizationId: string
  productId: string
  required: boolean
}) => {
  const [query, setQuery] = useState('')
  const { data: discounts, isLoading } = useDiscounts(organizationId, {
    query: query || undefined,
    limit: 100,
    sorting: ['name'],
  })
  const [selectedDiscount, setSelectedDiscount] = useState<
    schemas['Discount'] | null
  >(null)
  const eligibleDiscounts = (discounts?.items ?? []).filter(
    (discount) =>
      isFullForeverDiscount(discount) &&
      isDiscountApplicableToProduct(discount, productId),
  )

  return (
    <FormField
      control={control}
      name="discount_id"
      rules={{ required: required && 'Select a discount' }}
      render={({ field }) => (
        <FormItem>
          <FormLabel>Discount</FormLabel>
          <Box alignItems="center" columnGap="s">
            <Combobox
              items={eligibleDiscounts}
              value={field.value || null}
              selectedItem={
                selectedDiscount?.id === field.value ? selectedDiscount : null
              }
              onChange={(value) => {
                if (value === null) return
                setSelectedDiscount(
                  eligibleDiscounts.find(({ id }) => id === value) ?? null,
                )
                field.onChange(value)
              }}
              onQueryChange={setQuery}
              getItemValue={(discount) => discount.id}
              getItemLabel={(discount) => discount.name}
              isLoading={isLoading}
              placeholder="Select a discount"
              searchPlaceholder="Search discounts…"
              emptyLabel="No 100% forever discount applies to this product"
              className="flex-1"
            />
            {!required && field.value && (
              <Button
                size="icon"
                variant="ghost"
                type="button"
                aria-label="Remove discount"
                onClick={() => field.onChange('')}
              >
                <XIcon className="h-4 w-4" />
              </Button>
            )}
          </Box>
          <FormDescription>
            {required
              ? 'This product needs a 100% discount that lasts forever. Otherwise, send the customer through a checkout.'
              : 'Optional. A 100% forever discount keeps the subscription free once the trial ends. Without one, the customer needs a payment method by then.'}
          </FormDescription>
          <FormMessage />
        </FormItem>
      )}
    />
  )
}
