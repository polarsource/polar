'use client'

import { useOnboardingV2Tracking } from '@/hooks/onboardingV2'
import { api } from '@/utils/client'
import { formatCountry } from '@/utils/formatters'
import { enums, schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { Alert, Button } from '@polar-sh/orbit'
import CountryPicker from '@polar-sh/ui/components/atoms/CountryPicker'
import { Input } from '@polar-sh/orbit'

import { Tabs, TabsList, TabsTrigger } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useRouter } from 'next/navigation'
import { useEffect, useMemo, useState } from 'react'
import {
  useForm,
  useFormContext,
  useWatch,
  useFormState,
} from 'react-hook-form'
import slugify from 'slugify'
import {
  ORGANIZATION_SLUG_MAX_LENGTH,
  containsBlockedWord,
} from '@/utils/blocked-words'
import { CurrencySelector } from '../CurrencySelector'
import { useOnboardingData } from './OnboardingContext'
import { OnboardingShell } from './OnboardingShell'
import { SlugPreview } from './SlugPreview'

interface FormSchema {
  organizationType: 'individual' | 'company'
  name: string
  slug: string
  default_presentment_currency: string
  country: string
  legal_entity: {
    registered_name: string
  }
}

function FormSync() {
  const { updateData } = useOnboardingData()
  const values = useWatch<FormSchema>()

  useEffect(() => {
    updateData({
      orgName: values.name,
      orgSlug: values.slug,
      defaultCurrency: values.default_presentment_currency,
      organizationType: values.organizationType,
      businessCountry: values.country,
      registeredBusinessName: values.legal_entity?.registered_name,
    })
  }, [values, updateData])

  return null
}

function OrgNameSync({
  editedSlug,
  editedBusinessName,
}: {
  editedSlug: boolean
  editedBusinessName: boolean
}) {
  const { setValue } = useFormContext<FormSchema>()
  const name = useWatch<FormSchema, 'name'>({ name: 'name' })

  useEffect(() => {
    if (!editedSlug && name) {
      setValue(
        'slug',
        slugify(name, { lower: true, strict: true }).slice(
          0,
          ORGANIZATION_SLUG_MAX_LENGTH,
        ),
      )
    }
  }, [name, editedSlug, setValue])

  useEffect(() => {
    if (!editedBusinessName && name) {
      setValue('legal_entity.registered_name', name)
    }
  }, [name, editedBusinessName, setValue])

  return null
}

function CompanyFields({
  onEditBusinessName,
}: {
  onEditBusinessName: () => void
}) {
  const organizationType = useWatch<FormSchema, 'organizationType'>({
    name: 'organizationType',
  })

  if (organizationType !== 'company') return null

  return (
    <FormField
      name="legal_entity.registered_name"
      rules={{ required: 'Registered business name is required' }}
      render={({ field }) => (
        <FormItem className="w-full">
          <FormLabel>Registered Business Name</FormLabel>
          <FormControl>
            <Input
              {...field}
              placeholder="Acme Corporation Ltd."
              onChange={(e) => {
                field.onChange(e)
                onEditBusinessName()
              }}
            />
          </FormControl>
          <FormMessage />
        </FormItem>
      )}
    />
  )
}

function CurrencyAndCountryFields() {
  const organizationType = useWatch<FormSchema, 'organizationType'>({
    name: 'organizationType',
  })
  const country = useWatch<FormSchema, 'country'>({
    name: 'country',
  })

  const isUnsupportedCountry =
    country !== '' &&
    !(enums.stripeAccountCountryValues as readonly string[]).includes(country)

  const countryDisplayName = useMemo(() => {
    if (!country) return ''
    return formatCountry(country)
  }, [country])

  return (
    <Box flexDirection="column" rowGap="s">
      <Box
        display="grid"
        gap="m"
        gridTemplateColumns={
          organizationType === 'company'
            ? 'repeat(2, minmax(0, 1fr))'
            : 'repeat(1, minmax(0, 1fr))'
        }
      >
        <FormField
          name="default_presentment_currency"
          rules={{ required: 'Currency is required' }}
          render={({ field }) => (
            <FormItem className="w-full">
              <FormLabel>Default Payment Currency</FormLabel>
              <FormControl>
                <CurrencySelector
                  value={field.value as schemas['PresentmentCurrency']}
                  onChange={field.onChange}
                />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        {organizationType === 'company' && (
          <FormField
            name="country"
            rules={{ required: 'Business country is required' }}
            render={({ field }) => (
              <FormItem className="w-full">
                <FormLabel>Business Country</FormLabel>
                <FormControl>
                  <CountryPicker
                    allowedCountries={enums.addressInputCountryValues}
                    value={field.value}
                    onChange={field.onChange}
                    placeholder="Select country"
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
        )}
      </Box>

      {organizationType === 'company' && isUnsupportedCountry && (
        <Alert
          variant="warning"
          title={`Payouts are not available in ${countryDisplayName} yet`}
          description="You can still continue and we'll notify you when support is added."
        />
      )}
    </Box>
  )
}

function SubmitButton({ loading }: { loading: boolean }) {
  const name = useWatch<FormSchema, 'name'>({ name: 'name' })
  const slug = useWatch<FormSchema, 'slug'>({ name: 'slug' })
  return (
    <Box alignSelf="start">
      <Button
        type="submit"
        form="business-details"
        loading={loading}
        disabled={name.length === 0 || slug.length === 0}
      >
        Continue
      </Button>
    </Box>
  )
}

export function BusinessDetailsStep() {
  const router = useRouter()
  const { trackStepViewed, trackStepCompleted } = useOnboardingV2Tracking()
  const { data, updateData } = useOnboardingData()

  trackStepViewed('business')
  const [editedSlug, setEditedSlug] = useState(
    () =>
      (data.orgSlug ?? '') !==
      slugify(data.orgName ?? '', { lower: true, strict: true }),
  )
  const [editedBusinessName, setEditedBusinessName] = useState(
    () => (data.registeredBusinessName ?? '') !== (data.orgName ?? ''),
  )

  const form = useForm<FormSchema>({
    defaultValues: {
      organizationType: data.organizationType || 'individual',
      name: data.orgName || '',
      slug: data.orgSlug || '',
      default_presentment_currency: data.defaultCurrency || 'usd',
      country:
        data.businessCountry ||
        (data.organizationType === 'company' ? data.country : '') ||
        '',
      legal_entity: {
        registered_name: data.registeredBusinessName || '',
      },
    },
  })
  const { errors, isValidating, isSubmitting } = useFormState({
    control: form.control,
  })

  const { handleSubmit, setValue, getValues } = form

  const onSubmit = (formData: FormSchema) => {
    updateData({
      organizationType: formData.organizationType,
      orgName: formData.name,
      orgSlug: formData.slug,
      defaultCurrency: formData.default_presentment_currency,
      businessCountry: formData.country,
      registeredBusinessName: formData.legal_entity.registered_name,
    })

    trackStepCompleted('business')
    router.push('/onboarding/product')
  }

  return (
    <Form {...form}>
      <OnboardingShell
        title="Business Details"
        subtitle="Tell us about your organization so we can set things up."
        step="business"
        actions={<SubmitButton loading={isValidating || isSubmitting} />}
      >
        <Box
          as="form"
          id="business-details"
          onSubmit={handleSubmit(onSubmit)}
          flexDirection="column"
          rowGap="xl"
        >
          <FormSync />
          <OrgNameSync
            editedSlug={editedSlug}
            editedBusinessName={editedBusinessName}
          />

          <FormField
            control={form.control}
            name="organizationType"
            render={({ field }) => (
              <FormItem className="w-full">
                <FormLabel>Using Polar as</FormLabel>
                <FormControl>
                  <Tabs
                    value={field.value}
                    onValueChange={(value) => {
                      field.onChange(value)
                      if (value === 'individual') {
                        setValue('country', '')
                        setValue('legal_entity.registered_name', '')
                      } else if (!getValues('country') && data.country) {
                        setValue('country', data.country)
                      }
                    }}
                  >
                    <TabsList className="dark:bg-polar-900 w-full flex-row items-center rounded-full bg-gray-100">
                      <TabsTrigger
                        value="individual"
                        className="dark:data-[state=active]:bg-polar-800 grow rounded-full! data-[state=active]:bg-white"
                      >
                        Individual
                      </TabsTrigger>
                      <TabsTrigger
                        value="company"
                        className="dark:data-[state=active]:bg-polar-800 grow rounded-full! data-[state=active]:bg-white"
                      >
                        Business
                      </TabsTrigger>
                    </TabsList>
                  </Tabs>
                </FormControl>
              </FormItem>
            )}
          />

          <Box
            display="grid"
            gridTemplateColumns="repeat(2, minmax(0, 1fr))"
            gap="l"
          >
            <FormField
              control={form.control}
              name="name"
              rules={{
                required: 'Organization name is required',
                validate: (v) =>
                  !containsBlockedWord(v) || 'This name is not allowed.',
              }}
              render={({ field }) => (
                <FormItem className="w-full">
                  <FormLabel>Organization Name</FormLabel>
                  <FormControl>
                    <Input {...field} placeholder="Acme Inc." />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="slug"
              rules={{
                required: 'Slug is required',
                maxLength: {
                  value: ORGANIZATION_SLUG_MAX_LENGTH,
                  message: `Slug must be ${ORGANIZATION_SLUG_MAX_LENGTH} characters or fewer.`,
                },
                validate: async (v) => {
                  if (containsBlockedWord(v)) return 'This slug is not allowed.'
                  const body = { slug: v, name: form.getValues('name') }
                  const { data: result, error } = await api.POST(
                    '/v1/organizations/check-slug',
                    { body },
                  )
                  if (error || !result) {
                    return 'Could not validate slug. Please try again.'
                  }
                  if (!result.available) {
                    return 'This slug is not available.'
                  }
                  return true
                },
              }}
              render={({ field }) => (
                <FormItem className="w-full">
                  <Box alignItems="baseline" columnGap="s">
                    <FormLabel>Organization Slug</FormLabel>
                    <SlugPreview />
                  </Box>
                  <FormControl>
                    <Input
                      {...field}
                      placeholder="acme-inc"
                      maxLength={ORGANIZATION_SLUG_MAX_LENGTH}
                      onChange={(e) => {
                        field.onChange(
                          slugify(e.target.value, {
                            lower: true,
                            trim: false,
                            strict: true,
                          }),
                        )
                        setEditedSlug(true)
                      }}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          </Box>

          <CompanyFields
            onEditBusinessName={() => setEditedBusinessName(true)}
          />

          <CurrencyAndCountryFields />

          {errors.root && (
            <Alert
              variant="danger"
              title={errors.root.message ?? 'Something went wrong'}
            />
          )}
        </Box>
      </OnboardingShell>
    </Form>
  )
}
