'use client'

import { DisputeEvidenceCopy, DisputePolarEvidenceLabel } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Textarea } from '@polar-sh/orbit/ui/textarea'
import { DisputeEvidenceUpload } from './DisputeEvidenceUpload'

type DisputeEvidenceField = schemas['DisputeEvidenceField']

export interface DisputeEvidenceValue {
  text?: string
  fileId?: string
  isUploading?: boolean
}

export type DisputeEvidenceValues = Partial<
  Record<DisputeEvidenceField, DisputeEvidenceValue>
>

export const toDisputeEvidenceItems = (
  values: DisputeEvidenceValues,
): schemas['DisputeEvidenceItem'][] =>
  Object.entries(values).flatMap(
    ([field, value]): schemas['DisputeEvidenceItem'][] => {
      const text = value.text?.trim()
      if (value.fileId) {
        return [{ field: field as DisputeEvidenceField, file_id: value.fileId }]
      }
      return text ? [{ field: field as DisputeEvidenceField, text }] : []
    },
  )

interface Props {
  organization: schemas['Organization']
  requirements: schemas['DisputeEvidenceRequirement'][]
  values: DisputeEvidenceValues
  onChange: (
    update: (previous: DisputeEvidenceValues) => DisputeEvidenceValues,
  ) => void
}

export const DisputeEvidenceFields = ({
  organization,
  requirements,
  values,
  onChange,
}: Props) => {
  const merchantRequirements = requirements.filter(
    ({ field, source }) => source === 'merchant' && DisputeEvidenceCopy[field],
  )
  const polarLabels = requirements.flatMap(({ field, source }) => {
    const label = DisputePolarEvidenceLabel[field]
    return source === 'polar' && label ? [label] : []
  })

  const setValue = (field: DisputeEvidenceField, value: DisputeEvidenceValue) =>
    onChange((previous) => ({ ...previous, [field]: value }))

  return (
    <>
      {merchantRequirements.map(({ field, kind }) => (
        <Box key={field} flexDirection="column" rowGap="xs">
          <Box flexDirection="column" rowGap="xs" marginBottom="s">
            <Text variant="heading-xxs" as="h3">
              {DisputeEvidenceCopy[field]?.title}
            </Text>
            <Text variant="caption" color="muted">
              {DisputeEvidenceCopy[field]?.description}
            </Text>
          </Box>
          {kind === 'file' ? (
            <DisputeEvidenceUpload
              organization={organization}
              single
              onChange={({ fileIds, isUploading }) =>
                setValue(field, { fileId: fileIds[0], isUploading })
              }
            />
          ) : (
            <Textarea
              aria-label={DisputeEvidenceCopy[field]?.title}
              value={values[field]?.text ?? ''}
              onChange={(event) =>
                setValue(field, { text: event.target.value })
              }
              className="min-h-24"
              maxLength={20000}
            />
          )}
        </Box>
      ))}
      {polarLabels.length > 0 && (
        <Text variant="caption" color="muted">
          You don&apos;t need to provide the {polarLabels.join(', ')}. Polar
          adds them from the order.
        </Text>
      )}
    </>
  )
}
