import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { STATE_COLORS, STATE_LABELS, StepMarker, StepState } from './stepMarker'
import { currentPosition, migrationSteps } from './steps'

// One derived control: every segment carries the same 2px top track, and the
// filled length of that track is the only dimension encoding progress. Position
// and one consistent marker shape carry state; the current step uses primary
// (monochrome) color for its marker and label.
export function MigrationStepper({
  migration,
  panCurrentStepKey,
  benefitsOnly,
}: {
  migration: schemas['MerchantMigration']
  panCurrentStepKey?: string | null
  benefitsOnly: boolean
}) {
  if (migration.step === 'closed') {
    return null
  }
  const steps = migrationSteps(migration.source_platform, benefitsOnly)
  const position = currentPosition(migration, panCurrentStepKey, benefitsOnly)
  // A completed migration has every step behind it.
  const current = position.kind === 'completed' ? steps.length : position.index

  return (
    <Box as="ol" alignItems="stretch" columnGap="s">
      {steps.map((def, index) => {
        const state: StepState =
          index < current ? 'done' : index === current ? 'current' : 'upcoming'
        return <Segment key={def.key} label={def.short} state={state} />
      })}
    </Box>
  )
}

function Segment({ label, state }: { label: string; state: StepState }) {
  const reached = state !== 'upcoming'
  return (
    <Box
      as="li"
      // Colour and the marker carry the state visually; these carry it aloud.
      aria-current={state === 'current' ? 'step' : undefined}
      aria-label={`${label}, ${STATE_LABELS[state]}`}
      flex={1}
      minWidth={0}
      flexDirection="column"
      rowGap="s"
      paddingTop="s"
      borderTopWidth={2}
      borderStyle="solid"
      borderColor={reached ? 'border-primary' : 'border-secondary'}
    >
      <Box alignItems="center" columnGap="xs">
        <StepMarker state={state} />
        <Text
          fontSize={1}
          lineHeight="snug"
          color={STATE_COLORS[state]}
          lineClamp={1}
        >
          {label}
        </Text>
      </Box>
    </Box>
  )
}
