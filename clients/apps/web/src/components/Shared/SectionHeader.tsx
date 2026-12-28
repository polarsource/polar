import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode } from 'react'

// A section's title, with a way to everything in it when it shows a part.
export const SectionHeader = ({
  title,
  titleSlot,
  viewAll,
  aside,
}: {
  title?: string
  titleSlot?: ReactNode
  viewAll?: { href: string; label: string }
  aside?: ReactNode
}) => (
  <Box alignItems="baseline" justifyContent="between" gap="m">
    {titleSlot ??
      (title ? (
        <Text variant="body" as="h2">
          {title}
        </Text>
      ) : (
        <span />
      ))}
    <Box alignItems="center" gap="l">
      {aside}
      {viewAll && (
        <Link href={viewAll.href} className="flex items-center gap-1">
          <Text color="muted">{viewAll.label}</Text>
          <Box color="text-secondary">
            <ArrowRight className="size-3.5" />
          </Box>
        </Link>
      )}
    </Box>
  </Box>
)
