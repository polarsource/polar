import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode } from 'react'

// A section's title, with a way to everything in it when it shows a part.
export const MeterSectionHeader = ({
  title,
  viewAll,
  aside,
}: {
  title?: string
  viewAll?: { href: string; label: string }
  aside?: ReactNode
}) => (
  <Box alignItems="baseline" justifyContent="between" gap="m">
    {title ? (
      <Text fontSize={3} textWrap="pretty" as="h2">
        {title}
      </Text>
    ) : (
      <span />
    )}
    <Box alignItems="center" gap="l">
      {aside}
      {viewAll && (
        <Link href={viewAll.href} className="flex items-center gap-1">
          <Text color="text-secondary">{viewAll.label}</Text>
          <Box color="text-secondary">
            <ArrowRight className="size-3.5" />
          </Box>
        </Link>
      )}
    </Box>
  </Box>
)
