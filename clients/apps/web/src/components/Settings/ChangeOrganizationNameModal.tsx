'use client'

import {
  useOrganizationSlugCheck,
  useOrganizationSlugState,
  useUpdateOrganization,
  useUpdateOrganizationSlug,
} from '@/hooks/queries'
import { useDebouncedCallback } from '@/hooks/utils'
import { extractApiErrorMessage } from '@/utils/api/errors'
import {
  containsBlockedWord,
  ORGANIZATION_SLUG_MAX_LENGTH,
} from '@/utils/blocked-words'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Grid, Input, Modal } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { usePathname, useRouter } from 'next/navigation'
import { useId, useState } from 'react'
import slugify from 'slugify'
import { SlugPreviewGrid } from './OrganizationSlugPreview'

const toSlug = (value: string, trim: boolean = true) =>
  slugify(value, { lower: true, strict: true, trim }).slice(
    0,
    ORGANIZATION_SLUG_MAX_LENGTH,
  )

const Field = ({
  id,
  label,
  error,
  children,
}: {
  id: string
  label: string
  error?: string | null
  children: React.ReactNode
}) => (
  <Box flexDirection="column" rowGap="s">
    <label htmlFor={id} className="block text-sm font-medium">
      {label}
    </label>
    {children}
    {error && <p className="text-destructive text-sm font-medium">{error}</p>}
  </Box>
)

const ChangeOrganizationNameForm = ({
  organization,
  hide,
}: {
  organization: schemas['Organization']
  hide: () => void
}) => {
  const fieldId = useId()
  const router = useRouter()
  const pathname = usePathname()
  const currentSlug = organization.slug ?? ''

  const [name, setName] = useState(organization.name ?? '')
  const [slug, setSlug] = useState(currentSlug)
  const [slugEdited, setSlugEdited] = useState(false)
  const [checked, setChecked] = useState({ slug: currentSlug, name })
  const [error, setError] = useState<string | null>(null)

  const scheduleCheck = useDebouncedCallback(setChecked, 300)
  const { data: availability, isPlaceholderData } = useOrganizationSlugCheck(
    checked.slug ? checked : null,
  )

  const updateSlug = useUpdateOrganizationSlug()
  const updateOrganization = useUpdateOrganization()

  const change = (nextName: string, nextSlug: string) => {
    setName(nextName)
    setSlug(nextSlug)
    scheduleCheck({ slug: nextSlug, name: nextName })
  }

  const { data: slugState } = useOrganizationSlugState(organization.id)
  const isSlugLocked = slugState?.editable === false
  const isCurrentSlug = slug === currentSlug
  const isReservedByOrganization =
    slugState?.history.some(
      (change) => change.slug === slug && change.released_at === null,
    ) ?? false
  const isChecking =
    slug !== checked.slug || isPlaceholderData || availability === undefined
  const preview = availability?.preview ?? null

  const nameError =
    name.trim().length === 0
      ? 'Organization name is required.'
      : containsBlockedWord(name)
        ? 'This name is not allowed.'
        : null
  const slugError =
    slug.length === 0
      ? 'Slug is required.'
      : isChecking || isCurrentSlug || isReservedByOrganization
        ? null
        : !preview
          ? 'This slug is not valid.'
          : !availability.available
            ? 'This slug is not available.'
            : null

  const hasChanges = name !== (organization.name ?? '') || !isCurrentSlug
  const canSave =
    hasChanges && !nameError && !slugError && (isCurrentSlug || !isChecking)
  const isSaving = updateSlug.isPending || updateOrganization.isPending

  const onSave = async () => {
    setError(null)

    if (!isCurrentSlug) {
      const { error } = await updateSlug.mutateAsync({
        id: organization.id,
        slug,
      })
      if (error) {
        setError(extractApiErrorMessage(error, 'Could not change the slug.'))
        return
      }
    }

    if (name !== (organization.name ?? '')) {
      const { error } = await updateOrganization.mutateAsync({
        id: organization.id,
        body: { name },
      })
      if (error) {
        setError(extractApiErrorMessage(error, 'Could not change the name.'))
        return
      }
    }

    hide()

    if (!isCurrentSlug) {
      router.replace(
        pathname.replace(`/dashboard/${currentSlug}`, `/dashboard/${slug}`),
      )
    }
  }

  return (
    <Box flexDirection="column" rowGap="xl" padding="xl">
      {isSlugLocked && (
        <Alert
          variant="info"
          title="You already changed your slug. You can only change your slug once every 180 days."
        />
      )}

      <Grid templateColumns={{ base: '1fr', md: '1fr 1fr' }} gap="xl">
        <Field
          id={`${fieldId}-name`}
          label="Organization Name"
          error={nameError}
        >
          <Input
            id={`${fieldId}-name`}
            value={name}
            placeholder="Acme Inc"
            onChange={(e) =>
              change(
                e.target.value,
                slugEdited || isSlugLocked ? slug : toSlug(e.target.value),
              )
            }
          />
        </Field>

        <Field
          id={`${fieldId}-slug`}
          label="Organization Slug"
          error={slugError}
        >
          <Input
            id={`${fieldId}-slug`}
            value={slug}
            placeholder="acme-inc"
            maxLength={ORGANIZATION_SLUG_MAX_LENGTH}
            disabled={isSlugLocked}
            onChange={(e) => {
              change(name, toSlug(e.target.value, false))
              setSlugEdited(true)
            }}
          />
        </Field>
      </Grid>

      {preview && (
        <Box
          flexDirection="column"
          rowGap="l"
          padding="l"
          borderRadius="l"
          backgroundColor="background-secondary"
        >
          <Box flexDirection="column" rowGap="xs">
            <span className="text-sm font-medium">Preview</span>
            <span className="dark:text-polar-500 text-sm text-gray-500">
              How your customers will see you
            </span>
          </Box>
          <SlugPreviewGrid preview={preview} />
        </Box>
      )}

      {error && <Alert variant="danger" title={error} />}

      <Box columnGap="s" justifyContent="end">
        <Button type="button" variant="ghost" onClick={hide}>
          Cancel
        </Button>
        <Button
          type="button"
          onClick={onSave}
          disabled={!canSave}
          loading={isSaving}
        >
          Save
        </Button>
      </Box>
    </Box>
  )
}

export const ChangeOrganizationNameModal = ({
  organization,
  isShown,
  hide,
}: {
  organization: schemas['Organization']
  isShown: boolean
  hide: () => void
}) => (
  <Modal
    title="Change organization name"
    className="lg:w-[720px]"
    isShown={isShown}
    hide={hide}
    modalContent={
      <ChangeOrganizationNameForm organization={organization} hide={hide} />
    }
  />
)
