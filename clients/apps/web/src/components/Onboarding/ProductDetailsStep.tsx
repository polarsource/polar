'use client'

import * as Sentry from '@sentry/nextjs'
import { useCreateOrganization } from '@/hooks/queries'
import { AupVerdict, useAupValidation } from '@/hooks/useAupValidation'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import { TextArea } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useOnboardingV2Tracking } from '@/hooks/onboardingV2'
import { setOnboardingLaunched } from '@/utils/cookies'
import { useRouter } from 'next/navigation'
import { useEffect, useMemo, useState } from 'react'
import { useForm, useWatch, useFormState } from 'react-hook-form'
import { ChipSelect } from '@/components/Form/ChipSelect'
import { PRICING_MODELS, SELLING_CATEGORIES } from '@/utils/productCategories'
import { AUPBlocker } from './AUPBlocker'
import { LaunchSequence } from './LaunchSequence'
import { useOnboardingData } from './OnboardingContext'
import { OnboardingShell } from './OnboardingShell'

const SELLING_PLATFORMS: [
  NonNullable<schemas['OrganizationDetails']['switching_from']>,
  string,
][] = [
  ['paddle', 'Paddle'],
  ['lemon_squeezy', 'Lemon Squeezy'],
  ['gumroad', 'Gumroad'],
  ['stripe', 'Stripe'],
  ['other', 'Other'],
]

interface FormSchema {
  sellingCategories: string[]
  productDescription: string
  pricingModel: string[]
  supportEmail: string
  productUrl: string
  currentlySellingOn: string[]
}

const MIN_LENGTH = 30

const LAUNCH_STATUSES = [
  'Initializing organization',
  'Configuring payments',
  'Preparing your dashboard',
  'Ready',
]
const MAX_LENGTH = 3000

export function ProductDetailsStep() {
  const router = useRouter()
  const { data, updateData, clearData, setApiLoading, showApiResponse } =
    useOnboardingData()
  const { trackStepViewed, trackStepCompleted, trackCompleted } =
    useOnboardingV2Tracking()
  const createOrganization = useCreateOrganization()
  const [loading, setLoading] = useState<
    'submitting' | 'submitting-anyway' | null
  >(null)
  // Starts with the request to create the organization, and plays on once
  // it's made.
  const [launch, setLaunch] = useState<
    'idle' | 'creating' | 'created' | 'ending'
  >('idle')
  // The organization made, and the dashboard it lands on.
  const [created, setCreated] = useState<{ id: string; slug: string } | null>(
    null,
  )
  // The launch is over: the dashboard, loaded while it played, takes over.
  // The panel holds the window until it does, and the dashboard fades in.
  const handOff = () => {
    if (!created || launch === 'ending') return
    trackCompleted(created.id)
    setOnboardingLaunched()
    setLaunch('ending')
    router.push(`/dashboard/${created.slug}`)
    clearData()
  }
  trackStepViewed('product')
  const aup = useAupValidation()

  const form = useForm<FormSchema>({
    defaultValues: {
      sellingCategories: data.sellingCategories || [],
      productDescription: data.productDescription || '',
      pricingModel: data.pricingModel || [],
      supportEmail: data.supportEmail || '',
      productUrl: data.productUrl || '',
      currentlySellingOn: data.currentlySellingOn || [],
    },
  })
  const { errors } = useFormState({ control: form.control })

  const { control, handleSubmit, setValue } = form

  // oxlint-disable-next-line react/incompatible-library
  const sellingCategories = useWatch({ control, name: 'sellingCategories' })
  const pricingModel = useWatch({ control, name: 'pricingModel' })
  const productDescription = useWatch({ control, name: 'productDescription' })
  const supportEmail = useWatch({ control, name: 'supportEmail' })
  const productUrl = useWatch({ control, name: 'productUrl' })
  const currentlySellingOn = useWatch({ control, name: 'currentlySellingOn' })

  useEffect(() => {
    updateData({
      sellingCategories,
      pricingModel,
      productDescription,
      supportEmail,
      productUrl,
      currentlySellingOn,
    })
  }, [
    sellingCategories,
    pricingModel,
    productDescription,
    supportEmail,
    productUrl,
    currentlySellingOn,
    updateData,
  ])

  const blockedSelected = useMemo(
    () =>
      sellingCategories.filter((name) =>
        SELLING_CATEGORIES.some((c) => c.name === name && c.prohibited),
      ),
    [sellingCategories],
  )

  const submitOrg = async (
    formData: FormSchema,
    verdict: AupVerdict | null,
  ) => {
    setApiLoading(true)

    if (!data.orgName || !data.orgSlug) {
      form.setError('root', {
        message: 'Business details are incomplete. Please start again.',
      })
      await showApiResponse(400, 'Failed to create organization')
      router.push('/onboarding/business')
      return false
    }

    const switching = formData.currentlySellingOn.length > 0
    const switchingFrom = (
      switching ? formData.currentlySellingOn[0] : null
    ) as schemas['OrganizationDetails']['switching_from']

    const { data: organization, error } = await createOrganization.mutateAsync({
      name: data.orgName,
      slug: data.orgSlug,
      default_presentment_currency: (data.defaultCurrency ||
        'usd') as schemas['PresentmentCurrency'],
      country: (data.businessCountry || undefined) as
        | schemas['OrganizationCreate']['country']
        | undefined,
      default_tax_behavior: 'location',
      legal_entity:
        data.organizationType === 'company'
          ? {
              type: 'company' as const,
              registered_name: data.registeredBusinessName ?? '',
            }
          : { type: 'individual' as const },
      ...(formData.supportEmail && { email: formData.supportEmail }),
      ...(formData.productUrl && { website: formData.productUrl }),
      details: {
        product_description: formData.productDescription,
        selling_categories: formData.sellingCategories,
        pricing_models: formData.pricingModel,
        switching,
        switching_from: switchingFrom,
      } satisfies schemas['OrganizationDetails'],
    })

    if (error) {
      const slugConflict =
        Array.isArray(error.detail) &&
        error.detail.some((e) => Array.isArray(e.loc) && e.loc.includes('slug'))

      if (slugConflict) {
        await showApiResponse(
          409,
          'This slug is no longer available. Please pick another.',
        )
        router.push('/onboarding/business')
        return false
      }

      form.setError('root', {
        message:
          typeof error.detail === 'string'
            ? error.detail
            : Array.isArray(error.detail)
              ? (error.detail[0]?.msg ?? 'Validation failed')
              : 'Something went wrong, please try again.',
      })
      await showApiResponse(400, 'Failed to create organization')
      return false
    }

    updateData({
      organizationId: organization.id,
      orgSlug: organization.slug,
    })

    trackStepCompleted('product', {
      organization_id: organization.id,
      ...(verdict && { aup_verdict: verdict }),
    })
    await showApiResponse(201, 'Created')
    setCreated({ id: organization.id, slug: organization.slug })
    router.prefetch(`/dashboard/${organization.slug}`)
    setLaunch('created')
    return true
  }

  // Launches as the organization is requested; any failure, a request that
  // never got through included, brings the form back with what went wrong.
  const launchOrg = async (
    formData: FormSchema,
    verdict: AupVerdict | null,
  ) => {
    setLaunch('creating')
    const success = await submitOrg(formData, verdict).catch((error) => {
      Sentry.captureException(error)
      form.setError('root', {
        message: 'Something went wrong, please try again.',
      })
      return false
    })
    if (!success) {
      setLoading(null)
      setLaunch('idle')
    }
  }

  const onSubmit = async (formData: FormSchema) => {
    const result = await aup.validate({
      product_description: formData.productDescription,
      selling_categories: formData.sellingCategories,
      pricing_models: formData.pricingModel,
    })

    if (!result.ok) {
      form.setError('root', {
        message: 'Something went wrong, please try again.',
      })
      return
    }

    if (result.verdict === 'DENY' || result.verdict === 'CLARIFY') return

    setLoading('submitting')
    await launchOrg(formData, result.verdict)
  }

  const onContinueAnyway = async () => {
    setLoading('submitting-anyway')
    await launchOrg(form.getValues(), aup.verdict)
  }

  const charCount = productDescription?.length ?? 0
  const canContinueAnyway =
    Boolean(aup.verdict) &&
    aup.history.length >= 2 &&
    productDescription.trim().length >= MIN_LENGTH &&
    !aup.isValidating

  const counterColor = useMemo(() => {
    if (charCount > MAX_LENGTH) return 'text-danger'
    if (charCount > 0 && charCount < MIN_LENGTH) return 'text-warning'
    return 'text-secondary'
  }, [charCount])

  return (
    <Form {...form}>
      <OnboardingShell
        title="Product Details"
        subtitle="Help us understand what you're building so we can tailor your experience."
        step="product"
        launchEnding={launch === 'ending'}
        launch={
          launch === 'idle' ? undefined : (
            <LaunchSequence
              statuses={LAUNCH_STATUSES}
              ready={launch === 'created' || launch === 'ending'}
              onDone={handOff}
            />
          )
        }
        actions={
          <Box alignItems="center" justifyContent="end" flexWrap="wrap" gap="s">
            <Box alignSelf="end">
              <Button
                type="submit"
                form="product-details"
                onClick={() => form.clearErrors()}
                loading={aup.isValidating || loading === 'submitting'}
                disabled={
                  loading === 'submitting-anyway' ||
                  blockedSelected.length > 0 ||
                  sellingCategories.length === 0 ||
                  pricingModel.length === 0 ||
                  productDescription.trim().length < MIN_LENGTH
                }
              >
                {aup.verdict ? 'Review again' : 'Launch Dashboard'}
              </Button>
            </Box>

            {canContinueAnyway && (
              <Box alignSelf="end">
                <Button
                  variant="ghost"
                  type="button"
                  onClick={onContinueAnyway}
                  disabled={loading === 'submitting'}
                  loading={loading === 'submitting-anyway'}
                >
                  Continue anyway
                </Button>
              </Box>
            )}
          </Box>
        }
      >
        <Box
          as="form"
          id="product-details"
          onSubmit={handleSubmit(onSubmit)}
          flexDirection="column"
          rowGap="xl"
        >
          <Box flexDirection="column" rowGap="m">
            <FormLabel>What are you selling?</FormLabel>
            <ChipSelect
              options={SELLING_CATEGORIES.map((c) => c.name)}
              selected={sellingCategories}
              onChange={(val) => setValue('sellingCategories', val)}
            />
          </Box>

          {blockedSelected.length > 0 && (
            <AUPBlocker categories={blockedSelected} />
          )}

          <FormField
            control={control}
            name="productDescription"
            rules={{ required: 'Please describe your product' }}
            render={({ field }) => (
              <FormItem className="w-full">
                <FormLabel>Describe your product</FormLabel>
                <FormControl>
                  <TextArea
                    {...field}
                    resizable={false}
                    placeholder="Tell us about what you're selling..."
                    className="min-h-10 rounded-xl px-3 py-2.5"
                    style={{ fieldSizing: 'content' } as React.CSSProperties}
                  />
                </FormControl>
                <Box alignItems="center" justifyContent="between" columnGap="s">
                  <FormMessage />
                  <Text fontSize={1} lineHeight="snug" color={counterColor}>
                    {charCount}/{MAX_LENGTH} (min {MIN_LENGTH})
                  </Text>
                </Box>
              </FormItem>
            )}
          />

          {aup.verdict && (
            <Alert
              variant="warning"
              title={
                aup.verdict === 'CLARIFY'
                  ? 'Please clarify your use case'
                  : 'Use case not supported'
              }
              description={aup.message}
            />
          )}

          {canContinueAnyway && (
            <Text fontSize={1} lineHeight="snug" color="text-secondary">
              You can continue setting up your account, but it may require
              manual review before you can accept payments.
            </Text>
          )}

          <Box flexDirection="column" rowGap="m">
            <FormLabel>Pricing model</FormLabel>
            <ChipSelect
              options={PRICING_MODELS}
              selected={pricingModel}
              onChange={(val) => setValue('pricingModel', val)}
            />
          </Box>

          <Box flexDirection="column" rowGap="m">
            <FormLabel>
              Currently selling on{' '}
              <Box as="span" color="text-tertiary">
                (optional)
              </Box>
            </FormLabel>
            <ChipSelect
              options={SELLING_PLATFORMS}
              selected={currentlySellingOn}
              onChange={(val) => setValue('currentlySellingOn', val)}
            />
          </Box>

          <Box
            display="grid"
            gridTemplateColumns={{
              base: 'repeat(1, minmax(0, 1fr))',
              md: 'repeat(2, minmax(0, 1fr))',
            }}
            gap="m"
          >
            <FormField
              control={control}
              name="supportEmail"
              render={({ field }) => (
                <FormItem className="w-full">
                  <FormLabel>
                    Support Email{' '}
                    <Box as="span" color="text-tertiary">
                      (optional)
                    </Box>
                  </FormLabel>
                  <FormControl>
                    <Input
                      {...field}
                      type="email"
                      placeholder="support@example.com"
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={control}
              name="productUrl"
              render={({ field }) => (
                <FormItem className="w-full">
                  <FormLabel>
                    Product URL{' '}
                    <Box as="span" color="text-tertiary">
                      (optional)
                    </Box>
                  </FormLabel>
                  <FormControl>
                    <Input
                      {...field}
                      type="url"
                      placeholder="https://example.com"
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          </Box>

          <Box flexDirection="column" rowGap="s">
            {errors.root && (
              <Alert
                variant="danger"
                title={errors.root.message ?? 'Something went wrong'}
              />
            )}
          </Box>
        </Box>
      </OnboardingShell>
    </Form>
  )
}
