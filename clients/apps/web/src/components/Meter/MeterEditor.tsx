'use client'

import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { SidePanel } from '@/components/Shared/SidePanel'
import { schemas } from '@polar-sh/client'
import { Button, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight } from '@polar-sh/orbit/icons'
import { Form } from '@polar-sh/ui/components/ui/form'
import Link from 'next/link'
import { type ReactNode } from 'react'
import { useFormState, useWatch, type UseFormReturn } from 'react-hook-form'
import MeterForm from './MeterForm'
import { MeterPreview } from './MeterPreview'

// Creating and editing a meter: the definition on the left, and what it
// would match on the right, kept up to date as it changes.
export const MeterEditor = ({
  organization,
  form,
  title,
  backHref,
  submitLabel,
  onSubmit,
  locked = false,
  notice,
}: {
  organization: schemas['Organization']
  form: UseFormReturn<schemas['MeterCreate']>
  title: string
  backHref: string
  submitLabel: string
  onSubmit: (values: schemas['MeterCreate']) => Promise<void>
  // The filter and aggregation can't change once the meter has counted events.
  locked?: boolean
  notice?: ReactNode
}) => {
  const { control, handleSubmit } = form
  const filter = useWatch({ control, name: 'filter' })
  const aggregation = useWatch({ control, name: 'aggregation' })
  const { isSubmitting, errors } = useFormState({ control })
  const submit = handleSubmit(onSubmit)
  const preview = filter && aggregation && (
    <MeterPreview
      organization={organization}
      filter={filter}
      aggregation={aggregation}
    />
  )

  return (
    <DashboardBody
      wide
      detailView={<SidePanel persistent>{preview}</SidePanel>}
      title={
        <Box alignItems="center" gap="s" minWidth={0}>
          <Link href={backHref}>
            <Heading level={6} size="xxs" color="text-secondary">
              Meters
            </Heading>
          </Link>
          <Box color="text-tertiary">
            <ChevronRight className="size-4" />
          </Box>
          <Heading level={1} size="xxs" lineClamp={1}>
            {title}
          </Heading>
        </Box>
      }
      header={
        <Box alignItems="center" gap="s">
          <Link href={backHref}>
            <Button variant="ghost">Cancel</Button>
          </Link>
          <Button onClick={submit} loading={isSubmitting}>
            {submitLabel}
          </Button>
        </Box>
      }
    >
      <Box
        flexDirection="column"
        rowGap="xl"
        maxWidth={640}
        paddingBottom="3xl"
      >
        {notice}
        <Form {...form}>
          <form onSubmit={submit} className="flex flex-col gap-y-8">
            <MeterForm organizationId={organization.id} readOnly={locked} />
            {errors.root && (
              <Text color="text-danger">{errors.root.message}</Text>
            )}
          </form>
        </Form>
        {/* Wide screens show the preview in its own panel. */}
        <div className="lg:hidden">
          <Box
            flexDirection="column"
            borderRadius="l"
            borderWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            {preview}
          </Box>
        </div>
      </Box>
    </DashboardBody>
  )
}
