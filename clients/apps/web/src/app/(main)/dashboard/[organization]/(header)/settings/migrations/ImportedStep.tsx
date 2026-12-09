'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useId, useRef, useState } from 'react'
import { ImportedHandoff } from './ImportedHandoff'
import { useRecordSummary } from './review/recordSummary'
import { ReviewTable } from './review/ReviewTable'

// The table steps back behind the handoff panel, but stays one click away: an
// import can be partial, and more records can arrive from Stripe later.
export function ImportedStep({
  migrationId,
  onSetUpBenefits,
}: {
  migrationId: string
  onSetUpBenefits?: () => void
}) {
  const [expanded, setExpanded] = useState(false)
  const recordsRef = useRef<HTMLDivElement>(null)
  const panelId = useId()
  const outcome = useRecordSummary(migrationId)

  // Only the panel's own CTA scrolls, since it sends the merchant past content
  // they are already looking at.
  const reviewRecords = () => {
    setExpanded(true)
    recordsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <Box flexDirection="column" rowGap="l">
      <ImportedHandoff
        migrationId={migrationId}
        outcome={outcome}
        onReviewRecords={reviewRecords}
        onSetUpBenefits={onSetUpBenefits}
      />

      <Box
        ref={recordsRef}
        flexDirection="column"
        rowGap="l"
        padding="l"
        borderRadius="l"
        borderWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Box alignItems="center" justifyContent="between" columnGap="m">
          <Box alignItems="center" columnGap="s" minWidth={0}>
            <Text fontSize={1} lineHeight="snug" fontWeight="medium">
              Records
            </Text>
            <Text
              fontSize={1}
              lineHeight="snug"
              color="text-secondary"
              lineClamp={1}
            >
              {summary(outcome)}
            </Text>
          </Box>
          <Button
            size="sm"
            variant="ghost"
            aria-expanded={expanded}
            aria-controls={panelId}
            onClick={() => setExpanded((open) => !open)}
          >
            {expanded ? 'Hide' : 'Show'}
          </Button>
        </Box>

        {expanded && (
          <Box id={panelId} flexDirection="column">
            <ReviewTable migrationId={migrationId} />
          </Box>
        )}
      </Box>
    </Box>
  )
}

function summary(outcome: ReturnType<typeof useRecordSummary>): string {
  if (outcome.isLoading || outcome.isError) {
    return ''
  }
  const ready = outcome.counts.subscriptions.ready
  const toPrepare = outcome.selectableTotal
  const parts = [
    ready > 0 ? `${ready} ready to switch` : null,
    toPrepare > 0 ? `${toPrepare} to prepare` : null,
  ].filter(Boolean)
  return parts.join(' · ') || 'No subscriptions to prepare or switch'
}
