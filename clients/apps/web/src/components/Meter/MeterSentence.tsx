import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Fragment } from 'react'
import { describeMeter } from './meterDefinition'

const Code = ({ children }: { children: string }) => (
  <span className="dark:bg-polar-800 rounded bg-gray-100 px-1 py-px">
    <Text as="span" fontFamily="mono" fontSize={1} lineHeight="snug">
      {children}
    </Text>
  </span>
)

// What the meter measures, in one line: "Sums total_tokens on llm.completion
// events".
export const MeterSentence = ({
  meter,
}: {
  meter: {
    filter: schemas['Filter']
    aggregation: schemas['Meter']['aggregation']
  }
}) => {
  const { verb, property, eventNames, matchesNoEvents, hasMoreConditions } =
    describeMeter(meter)
  if (matchesNoEvents) {
    return (
      <Text as="p" color="text-secondary" textWrap="pretty">
        Matches no events: each event has one name, and this filter requires
        several. Combine the names in a single OR group instead.
      </Text>
    )
  }
  return (
    <Text as="p" color="text-secondary" textWrap="pretty">
      {verb}{' '}
      {property ? (
        <>
          <Code>{property}</Code> {eventNames.length > 0 ? 'on' : 'across'}{' '}
        </>
      ) : null}
      {eventNames.length > 0 ? (
        <>
          {eventNames.map((name, index) => (
            <Fragment key={name}>
              {index > 0 && (index === eventNames.length - 1 ? ' or ' : ', ')}
              <Code>{name}</Code>
            </Fragment>
          ))}{' '}
          events
        </>
      ) : (
        'matching events'
      )}
      {hasMoreConditions ? ', with more conditions' : ''}
    </Text>
  )
}
