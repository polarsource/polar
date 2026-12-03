import { schemas } from '@polar-sh/client'
import {
  Input,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  TextArea,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FormField } from './FormField'
import { BILLING_PLATFORM_OPTIONS } from './salesOptions'

export interface SalesFormValues {
  firstName: string
  lastName: string
  email: string
  company: string
  website: string
  currentBillingPlatform: schemas['SalesBillingPlatform'] | ''
  polarOrganizationSlug: string
  message: string
}

interface SalesFormFieldsProps {
  values: SalesFormValues
  onChange: <K extends keyof SalesFormValues>(
    key: K,
    value: SalesFormValues[K],
  ) => void
}

export const SalesFormFields = ({ values, onChange }: SalesFormFieldsProps) => (
  <>
    <Box
      display="grid"
      gridTemplateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }}
      gap="l"
    >
      <FormField label="First name" htmlFor="firstName">
        <Input
          id="firstName"
          value={values.firstName}
          onChange={(e) => onChange('firstName', e.target.value)}
          placeholder="Jane"
          required
        />
      </FormField>
      <FormField label="Last name" htmlFor="lastName">
        <Input
          id="lastName"
          value={values.lastName}
          onChange={(e) => onChange('lastName', e.target.value)}
          placeholder="Doe"
          required
        />
      </FormField>
    </Box>
    <FormField label="Work email" htmlFor="email">
      <Input
        id="email"
        type="email"
        value={values.email}
        onChange={(e) => onChange('email', e.target.value)}
        placeholder="you@company.com"
        required
      />
    </FormField>
    <Box
      display="grid"
      gridTemplateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }}
      gap="l"
    >
      <FormField label="Company" htmlFor="company">
        <Input
          id="company"
          value={values.company}
          onChange={(e) => onChange('company', e.target.value)}
          placeholder="Acme, Inc"
          required
        />
      </FormField>
      <FormField label="Website" htmlFor="website">
        <Input
          id="website"
          value={values.website}
          onChange={(e) => onChange('website', e.target.value)}
          placeholder="https://yourcompany.com"
          required
        />
      </FormField>
    </Box>
    <FormField label="Current billing platform" htmlFor="billingPlatform">
      <Select
        value={values.currentBillingPlatform}
        onValueChange={(value) =>
          onChange(
            'currentBillingPlatform',
            value as schemas['SalesBillingPlatform'],
          )
        }
      >
        <SelectTrigger id="billingPlatform">
          <SelectValue placeholder="Select..." />
        </SelectTrigger>
        <SelectContent>
          {BILLING_PLATFORM_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FormField>
    <FormField
      label="Polar organization slug, if you have one"
      htmlFor="polarOrganizationSlug"
    >
      <Input
        id="polarOrganizationSlug"
        value={values.polarOrganizationSlug}
        onChange={(e) => onChange('polarOrganizationSlug', e.target.value)}
        placeholder="acme-inc"
      />
    </FormField>
    <FormField label="What would you like to discuss?" htmlFor="message">
      <TextArea
        id="message"
        rows={4}
        minLength={10}
        maxLength={5000}
        value={values.message}
        onChange={(e) => onChange('message', e.target.value)}
        placeholder="Pricing, migration, usage-based billing, contract terms…"
        required
      />
    </FormField>
  </>
)
