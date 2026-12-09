import { schemas } from '@polar-sh/client'
import { Pill, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  RadioGroup,
  RadioGroupItem,
} from '@polar-sh/ui/components/ui/radio-group'
import { ScopeOption } from './importScopeCopy'

type Scope = schemas['MerchantMigrationImportScope']

export function ImportScopeChoice({
  options,
  value,
  onChange,
  badges,
  disabled,
}: {
  options: ScopeOption[]
  value: Scope
  onChange: (value: Scope) => void
  badges?: Partial<Record<Scope, string>>
  disabled?: boolean
}) {
  return (
    <RadioGroup
      aria-label="What to import"
      value={value}
      onValueChange={(next) => {
        const option = options.find((candidate) => candidate.value === next)
        if (option) onChange(option.value)
      }}
      disabled={disabled}
    >
      <Box
        flexDirection={{ base: 'column', md: 'row' }}
        columnGap="s"
        rowGap="s"
      >
        {options.map((option) => {
          const selected = option.value === value
          const id = `import-scope-${option.value}`
          return (
            <Box
              key={option.value}
              as="label"
              htmlFor={id}
              display="flex"
              flex={1}
              minWidth={0}
              flexDirection="column"
              rowGap="xs"
              padding="l"
              borderRadius="m"
              borderWidth={1}
              borderStyle="solid"
              borderColor="border-primary"
              boxShadow={selected ? 'm' : 'none'}
              backgroundColor={
                selected ? 'background-primary' : 'background-secondary'
              }
              cursor={disabled ? 'not-allowed' : 'pointer'}
              transitionProperty="common"
              transitionDuration="fast"
            >
              <Box alignItems="center" justifyContent="between" columnGap="s">
                <Box alignItems="center" columnGap="s">
                  <RadioGroupItem value={option.value} id={id} />
                  <Text fontSize={1} lineHeight="snug" fontWeight="medium">
                    {option.title}
                  </Text>
                </Box>
                {badges?.[option.value] ? (
                  <Pill color="gray">{badges[option.value]}</Pill>
                ) : null}
              </Box>
              <Box marginLeft="xl">
                <Text fontSize={1} lineHeight="snug" color="text-secondary">
                  {option.description}
                </Text>
              </Box>
            </Box>
          )
        })}
      </Box>
    </RadioGroup>
  )
}
