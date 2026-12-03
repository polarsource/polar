import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { Audience, AUDIENCES } from './audiences'

interface AudiencePickerProps {
  selected: Audience | null
}

export const AudiencePicker = ({ selected }: AudiencePickerProps) => (
  <Box
    as="nav"
    aria-label="Who are you?"
    display="grid"
    gridTemplateColumns={{ base: '1fr', md: 'repeat(3, 1fr)' }}
    gap="m"
  >
    {AUDIENCES.map((option) => {
      const isSelected = option.value === selected
      return (
        <Link
          key={option.value}
          href={`/contact?for=${option.value}`}
          replace
          scroll={false}
          aria-current={isSelected ? 'page' : undefined}
        >
          <Box
            height="100%"
            flexDirection="column"
            rowGap="s"
            padding={{ base: 'xl', md: '2xl' }}
            backgroundColor={{
              base: isSelected ? 'background-card' : 'background-secondary',
              hover: 'background-card',
            }}
            transitionProperty="common"
            transitionDuration="fast"
            ease="decelerate"
          >
            <Text variant="heading-xxs" as="span">
              {option.title}
            </Text>
            <Text variant="body" as="span" color="muted" wrap="pretty">
              {option.description}
            </Text>
          </Box>
        </Link>
      )
    })}
  </Box>
)
