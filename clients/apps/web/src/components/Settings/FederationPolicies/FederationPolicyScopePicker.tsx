'use client'

import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import {
  ALL_SCOPES,
  hasAccess,
  isAreaOn,
  Scope,
  SCOPE_AREAS,
  ScopeResource,
  toggleAccess,
} from './federationPolicyScopes'

interface ScopeProps {
  value: Scope[]
  onChange: (scopes: Scope[]) => void
}

const AccessPill = ({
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
      <Text variant="caption" color={on ? 'inverse' : 'inherit'}>
        {label}
      </Text>
    </Box>
  </button>
)

const AccessPills = ({
  resources,
  name,
  suffix = '',
  value,
  onChange,
}: ScopeProps & {
  resources: ScopeResource[]
  name: string
  suffix?: string
}) => (
  <Box gap="xs" flexShrink={0}>
    {(['read', 'write'] as const).map(
      (access) =>
        resources.some((resource) => resource[access]) && (
          <AccessPill
            key={access}
            label={`${access}${suffix}`}
            title={`${access}${suffix} ${name}`}
            on={isAreaOn(resources, access, value)}
            onClick={() => onChange(toggleAccess(value, resources, access))}
          />
        ),
    )}
  </Box>
)

export const FederationPolicyScopePicker = ({
  value,
  onChange,
}: ScopeProps) => {
  const [expandedArea, setExpandedArea] = useState<string | null>(null)
  const selectedCount = ALL_SCOPES.filter((scope) =>
    value.includes(scope),
  ).length
  const allSelected = selectedCount === ALL_SCOPES.length

  return (
    <Box flexDirection="column" rowGap="m">
      <Box alignItems="center" justifyContent="between" gap="m">
        <Box alignItems="baseline" gap="s">
          <Text variant="title">Scopes</Text>
          {selectedCount > 0 && (
            <Text variant="caption" color="muted">
              {selectedCount} selected
            </Text>
          )}
        </Box>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() =>
            onChange(
              allSelected
                ? value.filter((scope) => !ALL_SCOPES.includes(scope))
                : [...new Set([...value, ...ALL_SCOPES])],
            )
          }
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
        {SCOPE_AREAS.map((area, areaIndex) => {
          const granted = area.resources.filter((resource) =>
            hasAccess(resource, value),
          )
          const expanded = expandedArea === area.label
          return (
            <Box
              as="li"
              key={area.label}
              display="flex"
              flexDirection="column"
              borderBottomWidth={areaIndex < SCOPE_AREAS.length - 1 ? 1 : 0}
              borderStyle="solid"
              borderColor="border-secondary"
            >
              <Box alignItems="center" gap="l" paddingVertical="s">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => setExpandedArea(expanded ? null : area.label)}
                  className="min-w-0 flex-1 cursor-pointer text-left"
                >
                  <Box alignItems="center" gap="s">
                    <Box
                      as="span"
                      display="inline-flex"
                      color="text-tertiary"
                      transform={expanded ? 'rotate(90deg)' : 'none'}
                      transitionProperty="common"
                      transitionDuration="base"
                      ease="decelerate"
                    >
                      <ChevronRight size={14} aria-hidden="true" />
                    </Box>
                    <Box flexDirection="column" minWidth={0}>
                      <Text>{area.label}</Text>
                      <Text variant="caption" color="muted" truncate>
                        {granted.length
                          ? `${granted.length} of ${area.resources.length} selected`
                          : 'None selected'}
                      </Text>
                    </Box>
                  </Box>
                </button>
                <AccessPills
                  resources={area.resources}
                  name={area.label}
                  suffix=" all"
                  value={value}
                  onChange={onChange}
                />
              </Box>
              {expanded && (
                <div className="animate-in fade-in slide-in-from-top-1 motion-reduce:slide-in-from-top-0 duration-200 ease-[cubic-bezier(0,0,0,1)]">
                  <Box
                    as="ul"
                    flexDirection="column"
                    paddingLeft="xl"
                    paddingBottom="s"
                  >
                    {area.resources.map((resource, index) => (
                      <Box
                        as="li"
                        key={resource.key}
                        display="flex"
                        alignItems="center"
                        justifyContent="between"
                        gap="l"
                        paddingVertical="s"
                        borderBottomWidth={
                          index < area.resources.length - 1 ? 1 : 0
                        }
                        borderStyle="solid"
                        borderColor="border-secondary"
                        minWidth={0}
                      >
                        <Text truncate>{resource.label}</Text>
                        <AccessPills
                          resources={[resource]}
                          name={resource.key}
                          value={value}
                          onChange={onChange}
                        />
                      </Box>
                    ))}
                  </Box>
                </div>
              )}
            </Box>
          )
        })}
      </Box>
    </Box>
  )
}
