'use client'

import {
  DisputeEvidenceCopy,
  DisputeEvidenceSection,
  DisputeEvidenceSectionTitle,
  DisputePolarEvidenceLabel,
  HIGH_IMPACT_MESSAGES_REASONS,
} from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { Textarea } from '@polar-sh/orbit/ui/textarea'
import { DisputeEvidenceUpload } from './DisputeEvidenceUpload'
import {
  DisputeFormAccordionItem,
  DisputeFormField,
} from './DisputeFormSection'

type DisputeEvidenceField = schemas['DisputeEvidenceField']

export interface DisputeEvidenceValue {
  text?: string
  fileId?: string
  isUploading?: boolean
}

export type DisputeEvidenceValues = Partial<
  Record<DisputeEvidenceField, DisputeEvidenceValue>
>

type DisputeEvidenceItem =
  | schemas['DisputeEvidenceText']
  | schemas['DisputeEvidenceFile']

export const toDisputeEvidenceItems = (
  values: DisputeEvidenceValues,
): DisputeEvidenceItem[] =>
  Object.entries(values).flatMap(([field, value]): DisputeEvidenceItem[] => {
    const text = value.text?.trim()
    if (value.fileId) {
      return [
        {
          field: field as schemas['DisputeEvidenceFile']['field'],
          file_id: value.fileId,
        },
      ]
    }
    return text
      ? [{ field: field as schemas['DisputeEvidenceText']['field'], text }]
      : []
  })

export const getPolarEvidenceNote = (
  requirements: schemas['DisputeEvidenceRequirement'][],
): string => {
  const labels = requirements.flatMap(({ field, source }) => {
    const label = DisputePolarEvidenceLabel[field]
    return source === 'platform' && label ? [label] : []
  })
  return labels.length > 0
    ? ` Polar adds the ${new Intl.ListFormat('en').format(labels)} from the order.`
    : ''
}

interface Props {
  organization: schemas['Organization']
  dispute: schemas['Dispute']
  values: DisputeEvidenceValues
  onChange: (
    update: (previous: DisputeEvidenceValues) => DisputeEvidenceValues,
  ) => void
}

export const DisputeEvidenceFields = ({
  organization,
  dispute,
  values,
  onChange,
}: Props) => {
  const setValue = (field: DisputeEvidenceField, value: DisputeEvidenceValue) =>
    onChange((previous) => ({ ...previous, [field]: value }))

  const sections = Object.keys(
    DisputeEvidenceSectionTitle,
  ) as DisputeEvidenceSection[]

  return sections.map((section) => {
    const requirements = dispute.evidence_requirements.filter(
      ({ field, source }) =>
        source === 'merchant' &&
        DisputeEvidenceCopy[field]?.section === section,
    )
    if (requirements.length === 0) return null

    return (
      <DisputeFormAccordionItem
        key={section}
        value={section}
        title={DisputeEvidenceSectionTitle[section]}
        highImpact={
          section === 'messages' &&
          HIGH_IMPACT_MESSAGES_REASONS.includes(dispute.reason)
        }
      >
        {requirements.map(({ field, kind }) => (
          <DisputeFormField
            key={field}
            label={DisputeEvidenceCopy[field]?.title ?? field}
            description={DisputeEvidenceCopy[field]?.description}
          >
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
          </DisputeFormField>
        ))}
      </DisputeFormAccordionItem>
    )
  })
}
