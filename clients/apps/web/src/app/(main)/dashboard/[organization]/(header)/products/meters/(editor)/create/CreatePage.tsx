'use client'

import { MeterEditor } from '@/components/Meter/MeterEditor'
import { toast } from '@/components/Toast/use-toast'
import { useCreateMeter, useMeter } from '@/hooks/queries/meters'
import { setValidationErrors } from '@/utils/api/errors'
import { isValidationError, schemas } from '@polar-sh/client'
import { Spinner } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useRouter, useSearchParams } from 'next/navigation'
import { useForm } from 'react-hook-form'

const BLANK_METER: schemas['MeterCreate'] = {
  name: '',
  filter: {
    conjunction: 'and',
    clauses: [{ property: 'name', operator: 'eq', value: '' }],
  },
  aggregation: { func: 'count' },
  unit: 'scalar',
}

const MeterCreateForm = ({
  organization,
  defaultValues,
}: {
  organization: schemas['Organization']
  defaultValues: schemas['MeterCreate']
}) => {
  const router = useRouter()
  const createMeter = useCreateMeter(organization.id)
  const form = useForm<schemas['MeterCreate']>({ defaultValues })
  const metersPath = `/dashboard/${organization.slug}/products/meters`

  const onSubmit = async (body: schemas['MeterCreate']) => {
    const { data: meter, error } = await createMeter.mutateAsync(body)
    if (error) {
      if (isValidationError(error.detail)) {
        setValidationErrors(error.detail, form.setError)
      } else {
        form.setError('root', { message: String(error.detail) })
      }
      return
    }
    toast({ title: `${meter.name} created` })
    router.push(`${metersPath}/${meter.id}`)
  }

  return (
    <MeterEditor
      organization={organization}
      form={form}
      title="New meter"
      backHref={metersPath}
      submitLabel="Create meter"
      onSubmit={onSubmit}
    />
  )
}

export default function CreatePage({
  organization,
}: {
  organization: schemas['Organization']
}) {
  const searchParams = useSearchParams()
  const fromId = searchParams.get('from')
  // A meter to start from, to measure the same thing in a new way.
  const { data: source, isLoading } = useMeter(fromId ?? '', {
    enabled: !!fromId,
  })

  if (fromId && isLoading) {
    return (
      <Box justifyContent="center" paddingVertical="4xl" width="100%">
        <Spinner />
      </Box>
    )
  }

  const defaultValues: schemas['MeterCreate'] = source
    ? {
        name: `${source.name} copy`,
        filter: source.filter,
        aggregation: source.aggregation,
        unit: source.unit,
        custom_label: source.custom_label,
        custom_multiplier: source.custom_multiplier,
      }
    : BLANK_METER

  return (
    <MeterCreateForm
      key={source?.id ?? 'blank'}
      organization={organization}
      defaultValues={defaultValues}
    />
  )
}
