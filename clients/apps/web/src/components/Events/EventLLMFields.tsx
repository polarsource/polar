import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronDown, ChevronRight } from '@polar-sh/orbit/icons'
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
        <Text tabularNums>{formatCount(group.tokens)}</Text>
      </Field>
    )
  }

  const Chevron = expanded ? ChevronDown : ChevronRight

  return (
    <>
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={breakdownId}
        onClick={(event) => {
          event.stopPropagation()
          setExpanded(!expanded)
        }}
      >
        <Box
          as="span"
          display="flex"
          alignItems="center"
          gap="m"
          minHeight={26}
          cursor="pointer"
          textAlign="left"
        >
          <Box as="span" display="block" width={84} flexShrink={0}>
            <Text as="span" color="muted">
              {group.label}
            </Text>
          </Box>
          <Box as="span" display="flex" alignItems="center" gap="xs">
            <Text as="span" tabularNums>
              {formatCount(group.tokens)}
            </Text>
            <Box as="span" display="flex" color="text-secondary">
              <Chevron size={14} aria-hidden />
            </Box>
          </Box>
        </Box>
      </button>
      <Box id={breakdownId} flexDirection="column">
        {expanded &&
          group.breakdown.map(({ label, tokens }) => (
            <Field key={label} label={label}>
              <Text tabularNums color="muted">
                {formatCount(tokens)}
              </Text>
            </Field>
          ))}
      </Box>
    </>
  )
}

export const EventLLMFields = ({ llm }: { llm: schemas['LLMMetadata'] }) => (
  <Box flexDirection="column">
    <Field label="Model">
      <Text truncate>{llm.model}</Text>
    </Field>
    <Field label="Vendor">
      <Text truncate>{llm.vendor}</Text>
    </Field>
    {llmTokenGroups(llm).map((group) => (
      <TokenGroupRows key={group.label} group={group} />
    ))}
  </Box>
)
