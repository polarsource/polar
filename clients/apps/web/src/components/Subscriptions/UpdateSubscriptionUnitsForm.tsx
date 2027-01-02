'use client'

import { useUpdateSubscription } from '@/hooks/queries/subscriptions'
import { extractApiErrorMessage, setValidationErrors } from '@/utils/api/errors'
import { getUnitBounds, getUnitLabels } from '@/utils/product'
import { isValidationError, schemas } from '@polar-sh/client'
import { Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useForm } from 'react-hook-form'
import { ProrationBehavior } from '../Settings/ProrationBehavior'
import { toast } from '../Toast/use-toast'
import { subscriptionUpdateValidationDiscriminators } from './utils'

export const UpdateSubscriptionUnitsForm = ({
  subscription,
  unitPrice,
  onUpdate,
  organization,
}: {
  subscription: schemas['Subscription']
  unitPrice: schemas['ProductPriceUnitBased']
  onUpdate?: () => void
  organization: schemas['Organization']
}) => {
  const updateSubscription = useUpdateSubscription(subscription.id)

  const { min, max } = getUnitBounds(unitPrice)
  const { unitLabel, unitLabelPlural } = getUnitLabels(unitPrice)
  const countUnits = (count: number) =>
    `${count} ${count === 1 ? unitLabel : unitLabelPlural}`

  const defaultProrationBehavior =
    organization.subscription_settings.proration_behavior

  const form = useForm<schemas['SubscriptionUpdateUnits']>({
    defaultValues: {
      units: subscription.units ?? min,
      proration_behavior: defaultProrationBehavior,
    },
  })
  const { control, handleSubmit, setError } = form

  const onSubmit = async (body: schemas['SubscriptionUpdateUnits']) => {
    const { error } = await updateSubscription.mutateAsync(body)

    if (error) {
      if (error.detail)
        if (isValidationError(error.detail)) {
          setValidationErrors(
            error.detail,
            setError,
            undefined,
            subscriptionUpdateValidationDiscriminators,
          )
        } else {
          toast({
            title: 'Subscription update failed',
            description: `Error while updating ${unitLabelPlural} for ${subscription.product.name}: ${extractApiErrorMessage(error)}`,
          })
        }
      return
    }

    toast({
      title: 'Subscription updated',
      description: `The ${unitLabelPlural} for ${subscription.product.name} have been successfully updated`,
    })
    onUpdate?.()
  }

  return (
    <Form {...form}>
      <Box
        as="form"
        flexDirection="column"
        flexGrow={1}
        justifyContent="between"
        rowGap="xl"
        noValidate
        onSubmit={handleSubmit(onSubmit)}
      >
        <Box flexDirection="column" rowGap="xl">
          <FormField
            control={control}
            name="units"
            rules={{
              required: 'Enter a quantity',
              min: { value: min, message: `Minimum is ${countUnits(min)}` },
              max:
                max === null
                  ? undefined
                  : { value: max, message: `Maximum is ${countUnits(max)}` },
              validate: (value) =>
                Number.isInteger(value) || 'Must be a whole number',
            }}
            render={({ field }) => (
              <FormItem>
                <FormLabel>Total {unitLabelPlural}</FormLabel>
                <FormControl>
                  <Input
                    type="number"
                    min={min}
                    max={max ?? undefined}
                    step={1}
                    value={field.value ?? ''}
                    onChange={(e) => {
                      const value = e.target.value
                      field.onChange(value === '' ? undefined : Number(value))
                    }}
                  />
                </FormControl>
                <FormDescription>
                  Currently {countUnits(subscription.units ?? min)}.{' '}
                  {max === null
                    ? `Minimum ${min}.`
                    : `Between ${min} and ${max}.`}
                </FormDescription>
                <FormMessage />
              </FormItem>
            )}
          />
          {subscription.status !== 'trialing' && (
            <FormField
              control={control}
              name="proration_behavior"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Proration behavior</FormLabel>
                  <FormControl>
                    <div>
                      <ProrationBehavior
                        organization={organization}
                        value={field.value || defaultProrationBehavior}
                        onValueChange={field.onChange}
                      />
                    </div>
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          )}
        </Box>
        <Button
          type="submit"
          size="lg"
          className="capitalize"
          loading={updateSubscription.isPending}
          disabled={updateSubscription.isPending}
        >
          Update {unitLabelPlural}
        </Button>
      </Box>
    </Form>
  )
}
