import {
  entriesToMetadata,
  metadataToEntries,
} from '@/components/Metadata/utils'
import { useToast } from '@/components/Toast/use-toast'
import { useAlertIfUnsaved } from '@/hooks/editor'
import {
  useBenefits,
  useUpdateProduct,
  useUpdateProductBenefits,
} from '@/hooks/queries'
import {
  extractApiErrorMessage,
  findFirstErrorMessage,
  setProductValidationErrors,
} from '@/utils/api/errors'
import {
  formPriceToApiPrice,
  ProductEditOrCreateForm,
  productPriceToFormPrice,
} from '@/utils/product'
import { usePushRouteWithoutCache } from '@/utils/router'
import { isValidationError, schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Form } from '@polar-sh/ui/components/ui/form'
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FieldErrors } from 'react-hook-form'
import { useForm, useFormState } from 'react-hook-form'
import { DashboardBody } from '../Layout/DashboardLayout'
import { getStatusRedirect } from '../Toast/utils'
import { Benefits } from './Benefits/Benefits'
import ProductForm from './ProductForm/ProductForm'

export interface EditProductPageProps {
  organization: schemas['Organization']
  product: schemas['Product']
  returnTo?: string
}

export const EditProductPage = ({
  organization,
  product,
  returnTo,
}: EditProductPageProps) => {
  const pushRouteWithoutCache = usePushRouteWithoutCache()
  const { toast } = useToast()
  const benefitsQuery = useBenefits(organization.id, {
    limit: 200,
  })
  const organizationBenefits = useMemo(
    () => benefitsQuery.data?.items ?? [],
    [benefitsQuery],
  )
  const totalBenefitCount = benefitsQuery.data?.pagination?.total_count ?? 0

  // Store full benefit objects instead of just IDs to avoid lookup issues
  const [enabledBenefits, setEnabledBenefits] = useState<schemas['Benefit'][]>(
    product.benefits ?? [],
  )

  // Derive IDs from the benefit objects
  const enabledBenefitIds = useMemo(
    () => enabledBenefits.map((b) => b.id),
    [enabledBenefits],
  )

  const hasMeterCreditBenefit = useMemo(
    () => enabledBenefits.some((b) => b.type === 'meter_credit'),
    [enabledBenefits],
  )

  const form = useForm<ProductEditOrCreateForm>({
    defaultValues: {
      ...product,
      external_id: product.external_id ?? undefined,
      medias: product.medias.map((media) => media.id),
      full_medias: product.medias,
      prices: product.prices.map((price) => {
        const formPrice = productPriceToFormPrice(price)
        return {
          ...formPrice,
          price_currency:
            formPrice.price_currency as schemas['PresentmentCurrency'],
        }
      }),
      metadata: metadataToEntries(product.metadata),
    },
  })
  const { control, handleSubmit, setError } = form
  const formState = useFormState({ control })

  const onInvalid = useCallback(
    (errors: FieldErrors<ProductEditOrCreateForm>) => {
      const message =
        findFirstErrorMessage(errors) ?? 'Please check the form for errors'
      toast({ title: 'Validation Error', description: message })
    },
    [toast],
  )

  const originalBenefitIds = useMemo(
    () => product.benefits.map((b) => b.id),
    [product.benefits],
  )

  const hasBenefitsChanged = useMemo(
    () =>
      enabledBenefitIds.length !== originalBenefitIds.length ||
      enabledBenefitIds.some((id, index) => id !== originalBenefitIds[index]),
    [enabledBenefitIds, originalBenefitIds],
  )

  const alertOnUnsavedChanges = useAlertIfUnsaved()

  useEffect(() => {
    alertOnUnsavedChanges(formState.isDirty || hasBenefitsChanged)
  }, [formState.isDirty, hasBenefitsChanged, alertOnUnsavedChanges])

  const updateProduct = useUpdateProduct(organization)
  const updateBenefits = useUpdateProductBenefits(organization)

  const onSubmit = useCallback(
    async (productUpdate: ProductEditOrCreateForm) => {
      try {
        const {
          full_medias,
          metadata,
          recurring_interval: _recurringInterval,
          recurring_interval_count: _recurringIntervalCount,
          ...productUpdateRest
        } = productUpdate

        const { data: updatedProduct, error } = await updateProduct.mutateAsync(
          {
            id: product.id,
            body: {
              ...productUpdateRest,
              prices: productUpdateRest.prices.map(formPriceToApiPrice),
              medias: full_medias.map((media) => media.id),
              metadata: entriesToMetadata(metadata),
            },
          },
        )

        if (error) {
          if (isValidationError(error.detail)) {
            setProductValidationErrors(error.detail, setError)
            toast({
              title: 'Error',
              description: extractApiErrorMessage(error, 'An error occurred'),
            })
          } else {
            toast({
              title: 'Error',
              description: extractApiErrorMessage(error, 'An error occurred'),
            })
          }
          return
        }

        // In a versioned catalog the update returns the product's new version.
        let currentId = updatedProduct.id
        if (hasBenefitsChanged) {
          const { data } = await updateBenefits.mutateAsync({
            id: currentId,
            body: {
              benefits: enabledBenefitIds,
            },
          })
          currentId = data?.id ?? currentId
        }

        pushRouteWithoutCache(
          getStatusRedirect(
            returnTo ?? `/dashboard/${organization.slug}/products/${currentId}`,
            'Product Updated',
            `Product ${updatedProduct.name} was updated successfully`,
          ),
        )
      } catch (e) {
        toast({
          title: 'Error',
          description:
            e instanceof Error ? e.message : 'An unexpected error occurred',
        })
      }
    },
    [
      updateProduct,
      product.id,
      hasBenefitsChanged,
      pushRouteWithoutCache,
      organization.slug,
      returnTo,
      setError,
      toast,
      updateBenefits,
      enabledBenefitIds,
    ],
  )

  const onSelectBenefit = useCallback((benefit: schemas['Benefit']) => {
    setEnabledBenefits((benefits) => [...benefits, benefit])
  }, [])

  const onRemoveBenefit = useCallback((benefit: schemas['Benefit']) => {
    setEnabledBenefits((benefits) =>
      benefits.filter((b) => b.id !== benefit.id),
    )
  }, [])

  const onReorderBenefits = useCallback((benefits: schemas['Benefit'][]) => {
    setEnabledBenefits(benefits)
  }, [])

  const benefitsAdded = useMemo(
    () =>
      enabledBenefits.filter(
        (benefit) => !product.benefits.some(({ id }) => id === benefit.id),
      ),
    [enabledBenefits, product],
  )

  const benefitsRemoved = useMemo(
    () =>
      product.benefits.filter(
        (benefit) => !enabledBenefits.some(({ id }) => id === benefit.id),
      ),
    [enabledBenefits, product],
  )

  const isLoading = updateProduct.isPending || updateBenefits.isPending

  return (
    <DashboardBody
      title="Edit Product"
      wrapperClassName="max-w-(--breakpoint-md)!"
      className="gap-y-16"
      header={
        <Button
          onClick={handleSubmit(onSubmit, onInvalid)}
          loading={isLoading}
          disabled={isLoading}
        >
          Update Product
        </Button>
      }
    >
      <div className="dark:border-polar-700 dark:divide-polar-700 flex flex-col divide-y divide-gray-200 rounded-4xl border border-gray-200">
        <Form {...form}>
          <form
            onSubmit={handleSubmit(onSubmit, onInvalid)}
            className="flex flex-col gap-y-6"
          >
            <ProductForm
              organization={organization}
              update={true}
              hasMeterCreditBenefit={hasMeterCreditBenefit}
              benefitsSlot={
                <Benefits
                  organization={organization}
                  benefits={organizationBenefits}
                  totalBenefitCount={totalBenefitCount}
                  selectedBenefits={enabledBenefits}
                  onSelectBenefit={onSelectBenefit}
                  onRemoveBenefit={onRemoveBenefit}
                  onReorderBenefits={onReorderBenefits}
                />
              }
            />
          </form>
        </Form>
      </div>
      {(benefitsAdded.length > 0 || benefitsRemoved.length > 0) && (
        <div className="rounded-2xl bg-yellow-50 p-4 text-sm text-yellow-500 dark:bg-yellow-950">
          Existing customers will immediately{' '}
          {benefitsAdded.length > 0 && (
            <>
              get access to{' '}
              {benefitsAdded.map((benefit) => benefit.description).join(', ')}
            </>
          )}
          {benefitsRemoved.length > 0 && (
            <>
              {benefitsAdded.length > 0 && ' and '}lose access to{' '}
              {benefitsRemoved.map((benefit) => benefit.description).join(', ')}
            </>
          )}
          .
        </div>
      )}
      <div className="flex flex-row items-center gap-2 pb-12">
        <Button
          onClick={handleSubmit(onSubmit, onInvalid)}
          loading={isLoading}
          disabled={isLoading}
        >
          Update Product
        </Button>
      </div>
    </DashboardBody>
  )
}
