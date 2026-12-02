import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowBackOutlined } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode } from 'react'

// What the pages beside the versions list share: a title row, with the
// actions that go with it, over the content.
export const VersionsPageFrame = ({
  organization,
  title,
  actions,
  children,
}: {
  organization: schemas['Organization']
  title: ReactNode
  actions?: ReactNode
  children: ReactNode
}) => (
  <Box flexDirection="column" width="100%" paddingBottom="3xl">
    <Box
      alignItems="center"
      justifyContent="between"
      gap="l"
      paddingTop="2xl"
      paddingBottom="xl"
    >
      {/* Matches the Publish button height so drafts don't shift the header */}
      <Box alignItems="center" columnGap="l" minWidth={0} minHeight={40}>
        {/* The list sits beside the page from md up; on a phone it's a page
          of its own to go back to. */}
        <Link
          href={`/dashboard/${organization.slug}/products/versions`}
          aria-label="Back to versions"
          title="Back to versions"
          className="shrink-0 md:hidden"
        >
          <Box
            as="span"
            display="flex"
            color={{ base: 'text-secondary', hover: 'text-primary' }}
            transitionProperty="colors"
            transitionDuration="fast"
          >
            <ArrowBackOutlined fontSize="small" />
          </Box>
        </Link>
        {title}
      </Box>
      {actions}
    </Box>
    {children}
  </Box>
)
