'use client'

import { useEventNames } from '@/hooks/queries/events'
import useDebounce from '@/utils/useDebounce'
import { Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useId, useState } from 'react'

const MAX_SUGGESTIONS = 8

const formatCount = new Intl.NumberFormat('en-US', {
  notation: 'compact',
  maximumFractionDigits: 1,
})

// A text field for an event name, with the organization's own event names
// suggested under it as it's typed. Any name can be entered, including one
// that hasn't been sent yet.
export const EventNameInput = ({
  organizationId,
  value,
  onChange,
}: {
  organizationId: string
  value: string
  onChange: (value: string) => void
}) => {
  const listId = useId()
  const [open, setOpen] = useState(false)
  const [highlighted, setHighlighted] = useState(0)
  const query = useDebounce(value.trim(), 200)
  const { data } = useEventNames(organizationId, {
    limit: 20,
    sorting: ['-occurrences'],
    source: 'user',
    query: query || undefined,
  })
  const suggestions = (data?.pages.flatMap((page) => page.items) ?? [])
    // The exact name is already in the field.
    .filter((item) => item.name !== value)
    .slice(0, MAX_SUGGESTIONS)
  const showList = open && suggestions.length > 0

  const pick = (name: string) => {
    onChange(name)
    setOpen(false)
  }

  return (
    <div className="relative w-full">
      <Input
        value={value}
        placeholder="event.name"
        autoComplete="off"
        spellCheck={false}
        className="font-mono text-xs"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(event) => {
          onChange(event.target.value)
          setOpen(true)
          setHighlighted(0)
        }}
        onKeyDown={(event) => {
          if (!showList) return
          if (event.key === 'ArrowDown') {
            event.preventDefault()
            setHighlighted((index) => (index + 1) % suggestions.length)
          } else if (event.key === 'ArrowUp') {
            event.preventDefault()
            setHighlighted(
              (index) => (index - 1 + suggestions.length) % suggestions.length,
            )
          } else if (event.key === 'Enter') {
            event.preventDefault()
            pick(
              suggestions[Math.min(highlighted, suggestions.length - 1)].name,
            )
          } else if (event.key === 'Escape') {
            setOpen(false)
          }
        }}
      />
      {showList && (
        <div
          id={listId}
          role="listbox"
          className="dark:bg-polar-800 dark:border-polar-700 absolute top-full left-0 z-20 mt-1 w-max max-w-80 min-w-64 overflow-hidden rounded-xl border border-gray-200 bg-white p-1 shadow-xl"
        >
          {suggestions.map((item, index) => (
            <div
              key={item.name}
              role="option"
              aria-selected={index === highlighted}
              // Picked before the field loses focus and closes the list.
              onMouseDown={(event) => {
                event.preventDefault()
                pick(item.name)
              }}
              onMouseEnter={() => setHighlighted(index)}
              className={`cursor-pointer rounded-md px-2 py-1.5 ${index === highlighted ? 'dark:bg-polar-700 bg-gray-100' : ''}`}
            >
              <Box alignItems="center" justifyContent="between" gap="m">
                <Text
                  fontFamily="mono"
                  fontSize={1}
                  lineHeight="snug"
                  lineClamp={1}
                >
                  {item.name}
                </Text>
                <Text
                  fontSize={1}
                  lineHeight="snug"
                  color="text-secondary"
                  fontVariantNumeric="tabular-nums"
                >
                  {formatCount.format(item.occurrences)}
                </Text>
              </Box>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
