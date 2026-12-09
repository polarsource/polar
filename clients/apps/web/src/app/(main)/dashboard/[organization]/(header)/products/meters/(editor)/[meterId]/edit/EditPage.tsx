'use client'

import { MeterEditor } from '@/components/Meter/MeterEditor'
import { toast } from '@/components/Toast/use-toast'
import { useMetersActivity, useUpdateMeter } from '@/hooks/queries/meters'
import { setValidationErrors } from '@/utils/api/errors'
import { isValidationError, schemas } from '@polar-sh/client'
import { Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Lock } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useForm, useFormState } from 'react-hook-form'

export default function EditPage({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) {
  const router = useRouter()
  const updateMeter = useUpdateMeter(meter.id)
  const { data: activity, isLoading } = useMetersActivity([meter.id])
  // Once it has counted events, what it measures stays as it is. The server
  // has the final say, so this only decides what the form offers.
  const locked = !!activity?.[meter.id]
  const metersPath = `/dashboard/${organization.slug}/products/meters`
  const meterPath = `${metersPath}/${meter.id}`
  const form = useForm<schemas['MeterCreate']>({
    defaultValues: {
      name: meter.name,
      filter: meter.filter,
      aggregation: meter.aggregation,
      unit: meter.unit,
      custom_label: meter.custom_label,
      custom_multiplier: meter.custom_multiplier,
    },
  })

  const { dirtyFields } = useFormState({ control: form.control })

  const onSubmit = async ({
    filter,
    aggregation,
    ...rest
  }: schemas['MeterCreate']) => {
    // Only what changed, so a meter that's locked saves its name and unit.
    const { error } = await updateMeter.mutateAsync({
      ...rest,
      ...(!locked && dirtyFields.filter ? { filter } : {}),
      ...(!locked && dirtyFields.aggregation ? { aggregation } : {}),
    })
    if (error) {
      const lockedError = isValidationError(error.detail)
        ? error.detail.find(({ type }) => type === 'forbidden')
        : undefined
      if (lockedError) {
        form.setError('root', { message: lockedError.msg })
      } else if (isValidationError(error.detail)) {
        setValidationErrors(error.detail, form.setError)
      } else {
        form.setError('root', { message: String(error.detail) })
      }
      return
    }
    toast({ title: 'Meter saved' })
    router.push(meterPath)
    router.refresh()
  }

  if (isLoading) {
    return (
      <Box justifyContent="center" paddingVertical="4xl" width="100%">
        <Spinner />
      </Box>
    )
  }

  return (
    <MeterEditor
      organization={organization}
      form={form}
      title={meter.name}
      backHref={meterPath}
      submitLabel="Save"
      onSubmit={onSubmit}
      locked={locked}
      notice={
        locked && (
          <Box
            alignItems="start"
            gap="m"
            padding="l"
            borderRadius="l"
            borderWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
            backgroundColor="background-secondary"
          >
            <Box color="text-secondary" paddingTop="xs">
              <Lock className="size-4" />
            </Box>
            <Box flexDirection="column" rowGap="xs">
              <Text>What this meter measures is locked</Text>
              <Text color="text-secondary" textWrap="pretty">
                It has counted events, so its filter and aggregation stay as
                they are. To measure something else,{' '}
                <Link href={`${metersPath}/create?from=${meter.id}`}>
                  <Text as="span" color="text-accent">
                    start a new meter from this one
                  </Text>
                </Link>
                .
              </Text>
            </Box>
          </Box>
        )
      }
    />
  )
}
