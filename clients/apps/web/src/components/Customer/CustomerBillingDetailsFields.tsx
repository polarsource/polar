import { enums, type schemas } from '@polar-sh/client'
import { Grid, Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import CountryPicker from '@polar-sh/ui/components/atoms/CountryPicker'
import CountryStatePicker, {
  COUNTRIES_WITH_FIXED_STATE_OPTIONS,
  getStateLabel,
  hasFixedStateOptions,
  isValidFixedState,
} from '@polar-sh/ui/components/atoms/CountryStatePicker'
import {
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import {
  getTaxAddressFields,
  type TaxAddressField,
} from '@polar-sh/ui/lib/taxAddressFields'
import { useEffect } from 'react'
import { useFormContext, useFormState, useWatch } from 'react-hook-form'

type CustomerBillingDetailsForm = {
  billing_name?: string | null
  billing_address?: schemas['AddressInput'] | null
  tax_id?: string | null
}

type AddressTextField = 'line1' | 'line2' | 'postal_code' | 'city'

const isFixedStateCode = (state: string) =>
  COUNTRIES_WITH_FIXED_STATE_OPTIONS.some((country) =>
    state.startsWith(`${country}-`),
  )

const hasAnyBillingDetail = ({
  billing_address: address,
  tax_id,
}: CustomerBillingDetailsForm) =>
  !!tax_id ||
  !!address?.line1 ||
  !!address?.line2 ||
  !!address?.postal_code ||
  !!address?.city ||
  !!address?.state

const requiredTaxField = (field: TaxAddressField) => ({
  validate: (
    value: string | null | undefined,
    values: CustomerBillingDetailsForm,
  ) => {
    const country = values.billing_address?.country
    if (!country || !getTaxAddressFields(country).includes(field)) {
      return true
    }
    if (!value) {
      return 'This field is required'
    }
    if (
      field === 'state' &&
      hasFixedStateOptions(country) &&
      !isValidFixedState(country, value)
    ) {
      return 'This field is required'
    }
    return true
  },
})

const AddressInputField = ({
  name,
  placeholder,
  autoComplete,
}: {
  name: AddressTextField
  placeholder: string
  autoComplete: string
}) => {
  const { control } = useFormContext<CustomerBillingDetailsForm>()
  return (
    <FormField
      control={control}
      name={`billing_address.${name}`}
      rules={
        name === 'postal_code' || name === 'city'
          ? requiredTaxField(name)
          : undefined
      }
      render={({ field }) => (
        <FormItem>
          <FormControl>
            <Input
              type="text"
              autoComplete={autoComplete}
              placeholder={placeholder}
              {...field}
              value={field.value || ''}
            />
          </FormControl>
          <FormMessage />
        </FormItem>
      )}
    />
  )
}

export const CustomerBillingDetailsFields = ({
  savedState,
}: {
  savedState?: string | null
}) => {
  const { control, setValue, getValues, clearErrors } =
    useFormContext<CustomerBillingDetailsForm>()
  const country = useWatch({ control, name: 'billing_address.country' })
  const { errors } = useFormState({ control, name: 'billing_address' })

  useEffect(() => {
    const state = getValues('billing_address.state')
    const isValidForCountry = hasFixedStateOptions(country)
      ? isValidFixedState(country, state ?? '')
      : !isFixedStateCode(state ?? '')
    if (state && !isValidForCountry) {
      setValue('billing_address.state', null)
    }
    clearErrors([
      'billing_address.postal_code',
      'billing_address.city',
      'billing_address.state',
    ])
  }, [country, getValues, setValue, clearErrors])

  const showState =
    hasFixedStateOptions(country) ||
    (!!savedState && !isFixedStateCode(savedState))

  return (
    <>
      <FormField
        control={control}
        name="billing_name"
        render={({ field }) => (
          <FormItem>
            <FormLabel>Billing name</FormLabel>
            <FormControl>
              <Input
                type="text"
                autoComplete="off"
                placeholder="Company or legal name for invoices (optional)"
                {...field}
                value={field.value || ''}
              />
            </FormControl>
            <FormMessage />
          </FormItem>
        )}
      />
      <FormField
        control={control}
        name="tax_id"
        render={({ field }) => (
          <FormItem>
            <FormLabel>Tax ID</FormLabel>
            <FormControl>
              <Input
                type="text"
                autoComplete="off"
                {...field}
                value={field.value || ''}
              />
            </FormControl>
            <FormMessage />
          </FormItem>
        )}
      />
      <FormItem>
        <FormLabel>Billing address</FormLabel>
        <Box flexDirection="column" rowGap="s">
          <AddressInputField
            name="line1"
            placeholder="Line 1"
            autoComplete="off"
          />
          <AddressInputField
            name="line2"
            placeholder="Line 2"
            autoComplete="off"
          />
          <Grid templateColumns="repeat(2, 1fr)" columnGap="m">
            <AddressInputField
              name="postal_code"
              placeholder="Postal code"
              autoComplete="off"
            />
            <AddressInputField
              name="city"
              placeholder="City"
              autoComplete="off"
            />
          </Grid>
          {showState && (
            <FormField
              control={control}
              name="billing_address.state"
              rules={requiredTaxField('state')}
              render={({ field }) => (
                <FormItem>
                  <FormControl>
                    <CountryStatePicker
                      autoComplete="off"
                      country={country}
                      value={field.value || ''}
                      onChange={field.onChange}
                      placeholder={getStateLabel(country)}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          )}
          <FormField
            control={control}
            name="billing_address.country"
            rules={{
              validate: (value, values) =>
                !!value ||
                !hasAnyBillingDetail(values) ||
                'Country is required for a billing address or tax ID',
            }}
            render={({ field }) => (
              <FormItem>
                <FormControl>
                  <CountryPicker
                    autoComplete="off"
                    value={field.value || undefined}
                    onChange={field.onChange}
                    allowedCountries={enums.addressInputCountryValues}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          {errors.billing_address?.message && (
            <Text variant="caption" color="danger">
              {errors.billing_address.message}
            </Text>
          )}
        </Box>
      </FormItem>
    </>
  )
}
