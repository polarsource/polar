'use client'

import { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { MigrationSource } from '../sources'
import { LemonSqueezyRequestCopyStep } from './LemonSqueezyRequestCopyStep'
import { OpsUpdate } from './OpsUpdate'
import { StepCopy } from './panTransferCopy'
import { PanTransferStepForm } from './PanTransferStepForm'
import { StartCopyStep } from './StartCopyStep'

const START_COPY_STEP_KEY = 'start_copy'

interface Props {
  step: schemas['PanTransferStep']
  copy: StepCopy
  destinationAccountId: string | null
  migrationId: string
  source: MigrationSource
  sourceStripeAccountId?: string
}

export function PanTransferStepBody({
  step,
  copy,
  destinationAccountId,
  migrationId,
  source,
  sourceStripeAccountId,
}: Props) {
  if (source === 'lemon_squeezy') {
    // Lemon Squeezy starts the copy itself, so its start_copy step is only a
    // wait for the migreq id and renders as a plain step.
    if (step.key === 'request_copy') {
      return (
        <LemonSqueezyRequestCopyStep
          step={step}
          copy={copy}
          destinationAccountId={destinationAccountId}
          migrationId={migrationId}
        />
      )
    }
  } else if (step.key === START_COPY_STEP_KEY) {
    return (
      <StartCopyStep
        step={step}
        copy={copy}
        destinationAccountId={destinationAccountId}
        migrationId={migrationId}
        sourceStripeAccountId={sourceStripeAccountId}
      />
    )
  }

  const submittable = step.owner === 'merchant' && step.kind !== 'auto'
  // A newer backend: submitting would 422 on a field we never rendered, because
  // the accepted-input contract isn't on the wire.
  const fieldsUnknown = step.kind === 'input' && !copy.inputs?.length

  return (
    <Box flexDirection="column" rowGap="l">
      <Text color="text-secondary">{copy.description}</Text>

      {copy.guidance && (
        <Box as="ol" flexDirection="column" rowGap="xs">
          {copy.guidance.map((line, index) => (
            <Box as="li" key={line} display="flex" columnGap="s">
              {/* The list marker is reset away, so spell the order out. */}
              <Text color="text-secondary" fontVariantNumeric="tabular-nums">
                {index + 1}.
              </Text>
              <Text color="text-secondary">{line}</Text>
            </Box>
          ))}
        </Box>
      )}

      {copy.warning && <Alert variant="warning" title={copy.warning} />}

      <OpsUpdate step={step} />

      {submittable &&
        (fieldsUnknown || !copy.action ? (
          <Text color="text-secondary">
            This step needs a newer version of this page. Please refresh.
          </Text>
        ) : (
          <PanTransferStepForm
            copy={copy}
            migrationId={migrationId}
            stepKey={step.key}
          />
        ))}
    </Box>
  )
}
