import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { EventLLMFields } from '../EventLLMFields'
import { EventCardBase } from './EventCardBase'
import { UserEventCard } from './UserEventCard'

export interface LLMInferenceEventCardProps {
  event: schemas['UserEvent']
}

export const LLMInferenceEventCard = ({
  event,
}: LLMInferenceEventCardProps) => {
  const llmMetadata = '_llm' in event.metadata && event.metadata._llm

  if (!llmMetadata) return <UserEventCard event={event} />

  return (
    <Box flexDirection="column">
      <UserEventCard event={event} />
      <EventCardBase>
        <Box flexDirection="column" flexGrow={1} padding="s">
          <EventLLMFields llm={llmMetadata} />
        </Box>
      </EventCardBase>
    </Box>
  )
}
