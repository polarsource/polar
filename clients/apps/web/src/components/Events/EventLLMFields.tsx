import { Expandable, ToggleChevron } from '@/components/Shared/Expandable'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useId, useState } from 'react'
import { Field } from './EventDetailField'
import { LLMTokenGroup, llmTokenGroups } from './llmTokenGroups'

const formatCount = (count: number) =>
  new Intl.NumberFormat('en-US').format(count)

const TokenGroupRows = ({ group }: { group: LLMTokenGroup }) => {
  const [expanded, setExpanded] = useState(false)
  const breakdownId = useId()

  if (!group.breakdown.length) {
    return (
      <Field label={group.label}>
        <Text fontVariantNumeric="tabular-nums">
          {formatCount(group.tokens)}
        </Text>
      </Field>
    )
  }

  return (
    <>
      <button
        type="button"
        className="w-full cursor-pointer text-left"
        aria-expanded={expanded}
        aria-controls={breakdownId}
        onClick={(event) => {
          event.stopPropagation()
          setExpanded((open) => !open)
        }}
      >
        <Box
          as="span"
          display="flex"
          alignItems="center"
          gap="m"
          minHeight={26}
        >
          <Box as="span" display="block" width={84} flexShrink={0}>
            <Text as="span" color="text-secondary">
              {group.label}
            </Text>
          </Box>
          <Box as="span" display="flex" alignItems="center">
            <Text as="span" fontVariantNumeric="tabular-nums">
              {formatCount(group.tokens)}
            </Text>
            <ToggleChevron expanded={expanded} />
          </Box>
        </Box>
      </button>
      <Expandable expanded={expanded} id={breakdownId}>
        {group.breakdown.map(({ label, tokens }) => (
          <Field key={label} label={label}>
            <Text fontVariantNumeric="tabular-nums" color="text-secondary">
              {formatCount(tokens)}
            </Text>
          </Field>
        ))}
      </Expandable>
    </>
  )
}

export const EventLLMFields = ({ llm }: { llm: schemas['LLMMetadata'] }) => (
  <Box flexDirection="column">
    <Field label="Model">
      <Text lineClamp={1}>{llm.model}</Text>
    </Field>
    <Field label="Vendor">
      <Text lineClamp={1}>{llm.vendor}</Text>
    </Field>
    {llmTokenGroups(llm).map((group) => (
      <TokenGroupRows key={group.label} group={group} />
    ))}
  </Box>
)
