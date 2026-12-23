'use client'

import { DisputeContextView } from '@/components/Disputes/DisputeContextView'
import {
  DisputeEvidenceFields,
  DisputeEvidenceValues,
  getPolarEvidenceNote,
  toDisputeEvidenceItems,
} from '@/components/Disputes/DisputeEvidenceFields'
import {
  DisputeEvidenceState,
  DisputeEvidenceUpload,
} from '@/components/Disputes/DisputeEvidenceUpload'
import {
  DisputeFormAccordionItem,
  DisputeFormField,
  DisputeFormSection,
} from '@/components/Disputes/DisputeFormSection'
import { DisputeRespondTitle } from '@/components/Disputes/DisputeRespondTitle'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { toast } from '@/components/Toast/use-toast'
import { useReplyToSupportCase } from '@/hooks/queries/org'
import { useOrder } from '@/hooks/queries/orders'
import { schemas } from '@polar-sh/client'
import { Button, Input, Text, TextArea } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Accordion } from '@polar-sh/ui/components/ui/accordion'
import { Label } from '@polar-sh/ui/components/ui/label'
import {
  RadioGroup,
  RadioGroupItem,
} from '@polar-sh/ui/components/ui/radio-group'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'

const REASON_OPTIONS = [
  {
    value: 'cardholder_withdrew',
    label: 'The cardholder withdrew the dispute',
  },
  { value: 'cardholder_refunded', label: 'The cardholder was refunded' },
  {
    value: 'rightful_cardholder',
    label: 'The purchase was made by the rightful cardholder',
  },
  { value: 'other', label: 'Other' },
] as const satisfies readonly {
  value: schemas['DisputeWinReason']
  label: string
}[]

interface Props {
  organization: schemas['Organization']
  dispute: schemas['Dispute']
}

export const DisputeRespondView = ({ organization, dispute }: Props) => {
  const router = useRouter()
  const disputePath = `/dashboard/${organization.slug}/sales/disputes/${dispute.id}`
  const caseId = dispute.case_id
  const { data: order } = useOrder(dispute.order_id)

  const [reason, setReason] = useState<schemas['DisputeWinReason'] | ''>('')
  const [otherReason, setOtherReason] = useState('')
  const [explanation, setExplanation] = useState('')
  const [evidence, setEvidence] = useState<DisputeEvidenceState>({
    fileIds: [],
    isUploading: false,
  })
  const [evidenceValues, setEvidenceValues] = useState<DisputeEvidenceValues>(
    {},
  )
  const reply = useReplyToSupportCase()

  const hasReason = reason !== ''
  const otherReasonProvided =
    reason === 'other' ? otherReason.trim().length > 0 : true
  const hasExplanation = explanation.trim().length > 0
  const hasCase = caseId != null

  const isValid = hasReason && otherReasonProvided && hasExplanation && hasCase
  const isUploading =
    evidence.isUploading ||
    Object.values(evidenceValues).some((value) => value.isUploading)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!isValid || isUploading || caseId == null) {
      return
    }
    const result = await reply.mutateAsync({
      caseId,
      type: 'dispute',
      body: explanation.trim(),
      file_ids: evidence.fileIds,
      win_reason: reason || null,
      win_reason_other: reason === 'other' ? otherReason.trim() : null,
      evidence: toDisputeEvidenceItems(evidenceValues),
    })
    if (result.error) {
      toast({
        title: 'Something went wrong',
        description: 'Could not submit your response. Please try again.',
      })
      return
    }
    router.push(disputePath)
  }

  return (
    <DashboardBody
      title={<DisputeRespondTitle reason={dispute.reason} />}
      contextViewTitle="Details"
      contextViewClassName="bg-transparent dark:bg-transparent border-none rounded-none md:shadow-none"
      contextView={
        order ? (
          <DisputeContextView organization={organization} order={order} />
        ) : undefined
      }
    >
      <div className="w-full">
        <form onSubmit={handleSubmit}>
          <Box flexDirection="column" rowGap="2xl">
            <DisputeFormSection
              title="Your response"
              description="Tell us why the dispute should be decided in your favor."
            >
              <DisputeFormField label="Why should you win this dispute?">
                <RadioGroup
                  value={reason}
                  onValueChange={(value) =>
                    setReason(value as schemas['DisputeWinReason'])
                  }
                >
                  {REASON_OPTIONS.map((option) => (
                    <Box key={option.value} alignItems="center" columnGap="m">
                      <RadioGroupItem
                        value={option.value}
                        id={`reason-${option.value}`}
                      />
                      <Label
                        htmlFor={`reason-${option.value}`}
                        className="cursor-pointer"
                      >
                        {option.label}
                      </Label>
                    </Box>
                  ))}
                </RadioGroup>
                {reason === 'other' && (
                  <Input
                    value={otherReason}
                    onChange={(event) => setOtherReason(event.target.value)}
                    placeholder="Tell us why you should win"
                    maxLength={500}
                    autoFocus
                  />
                )}
              </DisputeFormField>
              <DisputeFormField
                label="Explain your case"
                description="Describe what happened and why the customer's claim is incorrect. Include dates and specifics."
              >
                <TextArea
                  value={explanation}
                  onChange={(event) => setExplanation(event.target.value)}
                  placeholder="Describe what happened…"
                  className="min-h-32"
                  maxLength={5000}
                />
                <Box justifyContent="end">
                  <Text variant="caption" color="muted">
                    {explanation.trim().length} / 5000
                  </Text>
                </Box>
              </DisputeFormField>
            </DisputeFormSection>

            <DisputeFormSection
              title="Evidence"
              description={`Add what you have. Everything here is optional, but each item strengthens your case.${getPolarEvidenceNote(dispute.evidence_requirements)}`}
            >
              <Accordion
                type="multiple"
                defaultValue={[
                  'messages',
                  'cancellation',
                  ...(dispute.reason === 'credit_not_processed'
                    ? ['refund']
                    : []),
                ]}
              >
                <DisputeEvidenceFields
                  organization={organization}
                  dispute={dispute}
                  values={evidenceValues}
                  onChange={setEvidenceValues}
                />
                <DisputeFormAccordionItem value="other" title="Other files">
                  <DisputeFormField
                    label="Other supporting files"
                    description="Anything else relevant to your case."
                  >
                    <DisputeEvidenceUpload
                      organization={organization}
                      onChange={setEvidence}
                    />
                  </DisputeFormField>
                </DisputeFormAccordionItem>
              </Accordion>
            </DisputeFormSection>

            <Box
              flexDirection="row"
              alignItems="center"
              justifyContent="end"
              flexWrap="wrap"
              gap="m"
            >
              <Text color="muted">
                You can only submit once, so check that everything is included.
              </Text>
              <Link href={disputePath}>
                <Button type="button" variant="ghost">
                  Cancel
                </Button>
              </Link>
              <Button
                type="submit"
                loading={reply.isPending}
                disabled={!isValid || isUploading}
              >
                Counter dispute
              </Button>
            </Box>
          </Box>
        </form>
      </div>
    </DashboardBody>
  )
}
