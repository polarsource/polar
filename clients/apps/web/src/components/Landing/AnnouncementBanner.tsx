'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { usePathname } from 'next/navigation'

const HREF = '/blog/zero-latency-metering'

/** A one-line announcement above the navigation, on desktop. Hidden on the post it links to. */
export const AnnouncementBanner = () => {
  const pathname = usePathname()
  if (pathname === HREF) return null
  return (
    <Link href={HREF}>
      <Box
        display={{ base: 'none', md: 'flex' }}
        width="100%"
        alignItems="center"
        justifyContent="center"
        columnGap="s"
        paddingVertical="m"
        backgroundColor="background-secondary"
        color={{ base: 'text-secondary', hover: 'text-primary' }}
        transitionProperty="colors"
        transitionDuration="fast"
      >
        <Text variant="default" color="inherit">
          Introducing zero-latency metering
        </Text>
        <ArrowRight size={14} />
      </Box>
    </Link>
  )
}
