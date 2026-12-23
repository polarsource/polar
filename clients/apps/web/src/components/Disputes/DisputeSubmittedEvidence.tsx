import { MessageAttachments } from '@/components/Chat/MessageAttachments'
import { type ChatAttachment } from '@/components/Chat/types'
import { ContextCard } from '@/components/Shared/ContextCard'
import { toChatAttachments } from '@/components/SupportCase/chatAdapter'
import {
  DisputeEvidenceCopy,
  getDisputeCounterMessageId,
} from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { DisputeEvidenceText } from './DisputeEvidenceText'

const EvidenceItem = ({
  title,
  text,
  attachments,
}: {
  title: string
  text?: string | null
  attachments: ChatAttachment[]
}) => (
  <Box flexDirection="column" rowGap="xs" minWidth="0">
    <Text color="muted">{title}</Text>
    {text && <DisputeEvidenceText title={title} text={text} />}
    <MessageAttachments attachments={attachments} inverse={false} />
  </Box>
)

export const DisputeSubmittedEvidence = ({
  requirements,
  thread,
}: {
  requirements: schemas['DisputeEvidenceRequirement'][]
  thread: schemas['SupportCaseThread'] | undefined
}) => {
  const evidence = thread?.evidence ?? []
  const order = requirements.map(({ field }) => field)
  const items = evidence.toSorted(
    (a, b) => order.indexOf(a.field) - order.indexOf(b.field),
  )
  const attachments = toChatAttachments(
    thread?.case.id,
    thread?.attachments ?? [],
  )

  const fieldAttachmentIds = new Set(
    evidence.map(({ attachment_id }) => attachment_id),
  )
  const counterMessageId = getDisputeCounterMessageId(thread)
  const otherFiles = attachments.filter(
    ({ id, messageId }) =>
      !fieldAttachmentIds.has(id) && messageId === counterMessageId,
  )
  const explanation = thread?.messages.find(
    ({ id }) => id === counterMessageId,
  )?.body

  if (!explanation && items.length === 0 && otherFiles.length === 0) return null

  return (
    <ContextCard>
      <Text variant="heading-xxs" as="h3">
        Your evidence
      </Text>
      {explanation && (
        <EvidenceItem
          title="Your explanation"
          text={explanation}
          attachments={[]}
        />
      )}
      {items.map(({ field, text, attachment_id }) => (
        <EvidenceItem
          key={field}
          title={DisputeEvidenceCopy[field]?.title ?? field}
          text={text}
          attachments={attachments.filter(({ id }) => id === attachment_id)}
        />
      ))}
      {otherFiles.length > 0 && (
        <EvidenceItem title="Other supporting files" attachments={otherFiles} />
      )}
    </ContextCard>
  )
}
