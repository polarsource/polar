'use client'

import { useOnboardingV2Tracking } from '@/hooks/onboardingV2'
import { useOrganizationSlugCheck } from '@/hooks/queries/org'
import { useDebouncedCallback } from '@/hooks/utils'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@polar-sh/ui/components/ui/popover'
import { useEffect, useState } from 'react'
import { useFormState, useWatch } from 'react-hook-form'
import { SlugPreviewCard } from '../Settings/OrganizationSlugPreview'

interface SlugFields {
  name: string
  slug: string
}

export const SlugPreview = () => {
  const name = useWatch<SlugFields, 'name'>({ name: 'name' })
  const slug = useWatch<SlugFields, 'slug'>({ name: 'slug' })
  const { errors } = useFormState<SlugFields>({ name: 'slug' })
  const { trackSlugPreviewOpened } = useOnboardingV2Tracking()

  const [checked, setChecked] = useState(() => (slug ? { slug, name } : null))
  const scheduleCheck = useDebouncedCallback(setChecked, 300)
  useEffect(() => {
    scheduleCheck(slug ? { slug, name } : null)
  }, [slug, name, scheduleCheck])

  const { data: result } = useOrganizationSlugCheck(checked)
  const preview = result?.preview ?? null
  const [lastPreview, setLastPreview] = useState(preview)
  if (preview && preview !== lastPreview) {
    setLastPreview(preview)
  }
  const shownPreview = preview ?? lastPreview

  return (
    <Popover
      onOpenChange={(open) => {
        if (open) {
          trackSlugPreviewOpened(slug.length > 0)
        }
      }}
    >
      <PopoverTrigger asChild>
        <button
          type="button"
          className="dark:text-polar-500 cursor-pointer text-xs text-gray-500 underline underline-offset-2 hover:no-underline"
        >
          What&apos;s this?
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="w-[min(28rem,calc(100vw-2rem))] overflow-hidden p-0"
      >
        {shownPreview ? (
          <SlugPreviewCard
            preview={shownPreview}
            title="Where customers see your slug"
            description="Pick something short & recognizable. It's on their card statements and invoices."
            dimmed={
              !slug ||
              !preview ||
              !result?.available ||
              errors.slug !== undefined
            }
          />
        ) : (
          <p className="p-4 text-sm">
            Your slug is part of your Customer Portal URL, card statement
            descriptor, invoice numbers and the address your customer emails
            come from. Enter one to preview them.
          </p>
        )}
      </PopoverContent>
    </Popover>
  )
}
