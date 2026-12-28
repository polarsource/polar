import AccessRestricted from '@/components/Finance/AccessRestricted'
import { MetadataForm } from '@/components/Metadata/MetadataForm'
import {
  type Metadata,
  type MetadataFormValues,
  entriesToMetadata,
  metadataToEntries,
} from '@/components/Metadata/utils'
import { useHasPermission } from '@/hooks/permissions'
import { setValidationErrors } from '@/utils/api/errors'
import { permissionDeniedMessage } from '@/utils/permissions'
import { schemas } from '@polar-sh/client'
import { Button, InlineModalHeader, Input, Text } from '@polar-sh/orbit'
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
import { useForm, useFormState } from 'react-hook-form'
import { CustomerBillingDetailsFields } from './CustomerBillingDetailsFields'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export type CustomerFormCustomer =
  | schemas['Customer']
  | schemas['OrderCustomer']
  | schemas['SubscriptionCustomer']

type CustomerFormValues = MetadataFormValues & {
  name: string
  email: string
  external_id: string
  billing_name: string
  billing_address?: schemas['AddressInput']
  tax_id: string
}

export type CustomerFormPayload = {
  name: string | null
  email?: string
  external_id?: string
  billing_name: string | null
  billing_address?: schemas['AddressInput']
  tax_id: string | null
  metadata: Metadata
}

const getDefaultValues = (
  customer: CustomerFormCustomer | undefined,
): CustomerFormValues => ({
  name: customer?.name ?? '',
  email: customer?.email ?? '',
  external_id: customer?.external_id ?? '',
  billing_name:
    customer?.billing_name && customer.billing_name !== customer.name
      ? customer.billing_name
      : '',
  billing_address: (customer?.billing_address ?? undefined) as
    | schemas['AddressInput']
    | undefined,
  tax_id: customer?.tax_id?.[0] ?? '',
  metadata: metadataToEntries(customer?.metadata ?? {}),
})

const toPayload = (values: CustomerFormValues): CustomerFormPayload => ({
  name: values.name || null,
  email: values.email || undefined,
  external_id: values.external_id || undefined,
  billing_name:
    values.billing_name && values.billing_name !== values.name
      ? values.billing_name
      : null,
  billing_address: values.billing_address?.country
    ? values.billing_address
    : undefined,
  tax_id: values.tax_id || null,
  metadata: entriesToMetadata(values.metadata),
})

const Section = ({
  title,
  children,
}: {
  title: string
  children: React.ReactNode
}) => (
  <Box flexDirection="column" rowGap="l" marginTop="l">
    <Text variant="heading-xxs" as="h3">
      {title}
    </Text>
    {children}
  </Box>
)

export const CustomerFormModal = ({
  title,
  submitLabel,
  organizationId,
  customer,
  onSubmit,
  onClose,
}: {
  title: string
  submitLabel: string
  organizationId: string
  customer?: CustomerFormCustomer
  onSubmit: (
    payload: CustomerFormPayload,
  ) => Promise<schemas['ValidationError'][] | void>
  onClose: () => void
}) => {
  const canManageCustomers = useHasPermission(
    organizationId,
    'customers:manage',
  )
  const form = useForm<CustomerFormValues>({
    defaultValues: getDefaultValues(customer),
  })
  const { isSubmitting } = useFormState({ control: form.control })

  const handleSubmit = async (values: CustomerFormValues) => {
    const errors = await onSubmit(toPayload(values))
    if (errors) {
      setValidationErrors(errors, form.setError)
    }
  }

  const header = (
    <InlineModalHeader hide={onClose}>
      <h2 className="text-xl">{title}</h2>
    </InlineModalHeader>
  )

  if (!canManageCustomers) {
    return (
      <Box flexDirection="column" height="100%">
        {header}
        <Box flex={1} flexDirection="column" alignItems="center" padding="xl">
          <AccessRestricted
            message={permissionDeniedMessage('customers:manage')}
          />
        </Box>
      </Box>
    )
  }

  const emailRequired = customer?.type !== 'team'

  return (
    <Box flexDirection="column" overflowY="auto">
      {header}
      <Box flexDirection="column" paddingHorizontal="2xl" paddingBottom="3xl">
        <Form {...form}>
          <Box
            as="form"
            onSubmit={form.handleSubmit(handleSubmit)}
            flexDirection="column"
            rowGap="2xl"
          >
            <Box flexDirection="column" rowGap="l">
              <FormField
                control={form.control}
                name="name"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Name</FormLabel>
                    <FormControl>
                      <Input {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={form.control}
                name="email"
                rules={{
                  required: emailRequired ? 'Email is required' : false,
                  validate: (value) =>
                    !value ||
                    EMAIL_PATTERN.test(value) ||
                    'Invalid email address',
                }}
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Email</FormLabel>
                    <FormControl>
                      <Input {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={form.control}
                name="external_id"
                disabled={!!customer?.external_id}
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>External ID</FormLabel>
                    <FormDescription>
                      An optional ID of the customer in your system. Once set,
                      it can&apos;t be updated.
                    </FormDescription>
                    <FormControl>
                      <Input {...field} />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <Section title="Billing details">
                <CustomerBillingDetailsFields
                  savedState={customer?.billing_address?.state}
                />
              </Section>
              <Section title="Metadata">
                <MetadataForm />
              </Section>
            </Box>
            <Box justifyContent="end">
              <Button type="submit" loading={isSubmitting}>
                {submitLabel}
              </Button>
            </Box>
          </Box>
        </Form>
      </Box>
    </Box>
  )
}
