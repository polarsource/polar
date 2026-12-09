'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { buildGroups } from './TreeMultiSelect'

// The scopes a token gets, one line per resource with a toggle for each kind
// of access. Scopes chosen ahead of time, like those the CLI asks for, show
// on their own until the rest are asked for.
export function ScopePicker<T extends string>({
  options,
  value,
  onChange,
}: {
  options: readonly T[]
  value: T[]
  onChange: (next: T[]) => void
}) {
  // Nothing picked yet: everything, to pick from.
  const [showingAll, setShowingAll] = useState(value.length === 0)
  const selected = new Set(value)
  const groups = buildGroups(options, ':')
  // With nothing picked, there's nothing to show on its own.
  const showAll = showingAll || value.length === 0
  const visibleGroups = showAll
    ? groups
    : groups.filter((group) => group.options.some((o) => selected.has(o)))
  const allSelected = options.every((option) => selected.has(option))

  const toggle = (option: T) =>
    onChange(
      selected.has(option)
        ? value.filter((v) => v !== option)
        : [...value, option],
    )

  return (
    <Box flexDirection="column" rowGap="m">
      <Box alignItems="center" justifyContent="between">
        <Text fontWeight="medium">Scopes</Text>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onChange(allSelected ? [] : [...options])}
        >
          {allSelected ? 'Clear all' : 'Select all'}
        </Button>
      </Box>
      <Box
        as="ul"
        flexDirection="column"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
      >
        {visibleGroups.map((group) => (
          <Box
            as="li"
            key={group.key}
            display="flex"
            alignItems="center"
            justifyContent="between"
            gap="l"
            paddingVertical="s"
            borderBottomWidth={1}
            borderStyle="solid"
            borderColor="border-secondary"
          >
            <Text>{group.label}</Text>
            <Box gap="xs" flexWrap="wrap" justifyContent="end">
              {group.options.map((option) => (
                <ScopeToggle
                  key={option}
                  label={option.includes(':') ? option.split(':')[1] : option}
                  title={option}
                  on={selected.has(option)}
                  onClick={() => toggle(option)}
                />
              ))}
            </Box>
          </Box>
        ))}
      </Box>
      {!showAll && (
        <Box>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setShowingAll(true)}
          >
            Show all {groups.length} resources
          </Button>
        </Box>
      )}
    </Box>
  )
}

// One kind of access to one resource, on or off.
const ScopeToggle = ({
  label,
  title,
  on,
  onClick,
}: {
  label: string
  title: string
  on: boolean
  onClick: () => void
}) => (
  <button
    type="button"
    role="switch"
    aria-checked={on}
    aria-label={title}
    title={title}
    onClick={onClick}
    className="cursor-pointer"
  >
    <Box
      paddingHorizontal="s"
      paddingVertical="xs"
      borderRadius="full"
      borderWidth={1}
      borderStyle="solid"
      borderColor={on ? 'border-primary' : 'border-secondary'}
      backgroundColor={on ? 'background-inverse' : undefined}
      color={{ base: 'text-tertiary', hover: 'text-primary' }}
      transitionProperty="colors"
      transitionDuration="fast"
    >
      <Text
        fontSize={1}
        lineHeight="snug"
        color={on ? 'text-inverse' : 'inherit'}
      >
        {label}
      </Text>
    </Box>
  </button>
)
