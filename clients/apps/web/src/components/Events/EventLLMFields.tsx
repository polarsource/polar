import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Field } from './EventDetailField'
import { llmTokenRows } from './llmTokenRows'

const formatCount = (count: number) =>
  new Intl.NumberFormat('en-US').format(count)

export const EventLLMFields = ({ llm }: { llm: schemas['LLMMetadata'] }) => (
  <Box flexDirection="column">
    <Field label="Model">
      <Text truncate>{llm.model}</Text>
    </Field>
    <Field label="Vendor">
      <Text truncate>{llm.vendor}</Text>
    </Field>
    {llmTokenRows(llm).map(({ label, tokens, level }) => (
      <Field key={label} label={label} level={level}>
        <Text tabularNums color={level > 0 ? 'muted' : undefined}>
          {formatCount(tokens)}
        </Text>
      </Field>
    ))}
  </Box>
)
