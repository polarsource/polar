'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { buildGroups, TreeMultiSelect } from './TreeMultiSelect'

// The scopes a token gets, summed up by resource, with the full tree a click
// away. For a token whose scopes were mostly chosen for you, like one the CLI
// asked for.
export function CollapsibleScopes<T extends string>({
  options,
  value,
  onChange,
}: {
  options: readonly T[]
  value: T[]
  onChange: (next: T[]) => void
}) {
  // Nothing picked yet: straight to picking.
  const [editing, setEditing] = useState(value.length === 0)

  if (editing) {
    return (
      <Box flexDirection="column" rowGap="m">
        <TreeMultiSelect
          title="Scopes"
          options={options}
          value={value}
          onChange={onChange}
        />
        {value.length > 0 && (
          <Box justifyContent="end">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setEditing(false)}
            >
              Done
            </Button>
          </Box>
        )}
      </Box>
    )
  }

  const selected = new Set(value)
  const groups = buildGroups(options, ':')
    .map((group) => ({
      label: group.label,
      access: group.options
        .filter((option) => selected.has(option))
        .map((option) => option.split(':').at(-1)),
    }))
    .filter((group) => group.access.length > 0)

  return (
    <Box flexDirection="column" rowGap="m">
      <Box alignItems="center" justifyContent="between">
        <Text variant="title">Scopes</Text>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setEditing(true)}
        >
          Edit
        </Button>
      </Box>
      <Box
        as="ul"
        flexDirection="column"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
      >
        {groups.map((group) => (
          <Box
            as="li"
            key={group.label}
            display="flex"
            justifyContent="between"
            gap="l"
            paddingVertical="s"
            borderBottomWidth={1}
            borderStyle="solid"
            borderColor="border-secondary"
          >
            <Text>{group.label}</Text>
            <Text color="muted">{group.access.join(', ')}</Text>
          </Box>
        ))}
      </Box>
    </Box>
  )
}
