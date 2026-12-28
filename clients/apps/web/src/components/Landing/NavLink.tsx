'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { ComponentProps, MouseEvent } from 'react'
import { twMerge } from 'tailwind-merge'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

/** The ghost-button shape the desktop nav's links share. `held` keeps the hover background on. */
export const navPill = (held: boolean) => ({
  paddingHorizontal: 's' as const,
  paddingVertical: 'xs' as const,
  borderRadius: 'full' as const,
  backgroundColor: held
    ? ('background-secondary' as const)
    : { hover: 'background-secondary' as const },
})

export const NavLink = ({
  href,
  className,
  children,
  isActive: _isActive,
  pill,
  target,
  onClick,
  ...props
}: Omit<ComponentProps<typeof Link>, 'href'> & {
  href: string
  isActive?: (pathname: string) => boolean
  /** Draws the link as a ghost button: padded, rounded, with a background on hover. */
  pill?: boolean
}) => {
  const pathname = usePathname()
  const isActive = _isActive ? _isActive(pathname) : pathname.startsWith(href)
  const isExternal = href.startsWith('http')
  const linkTarget = isExternal ? '_blank' : target

  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event)
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      (linkTarget && linkTarget !== '_self')
    ) {
      return
    }

    const hashIndex = href.indexOf('#')
    if (hashIndex === -1) return

    const targetId = href.slice(hashIndex + 1)
    if (!targetId) {
      // A bare `#` href is an action (e.g. mobile Login), not a destination
      event.preventDefault()
      return
    }

    const targetPath = href.slice(0, hashIndex) || '/'
    if (targetPath !== pathname) return

    event.preventDefault()
    // Toggle sidebar hack for mobile
    const delay = onClick ? 350 : 0
    window.setTimeout(() => {
      const element = document.getElementById(targetId)
      if (!element) return
      element.scrollIntoView()
      window.history.replaceState(null, '', href)
    }, delay)
  }

  return (
    <Link
      href={href}
      target={linkTarget}
      prefetch
      onClick={handleClick}
      className={twMerge(className)}
      {...props}
    >
      <Box
        as="span"
        display="inline-flex"
        color={{
          base: pill || isActive ? 'text-primary' : 'text-secondary',
          hover: 'text-primary',
        }}
        transitionProperty="colors"
        transitionDuration="fast"
        {...(pill ? navPill(false) : {})}
      >
        <span className={pill ? '*:font-medium!' : undefined}>
          <Text
            variant={pill ? 'heading-xxs' : 'body'}
            as="span"
            color="inherit"
          >
            {children}
          </Text>
        </span>
      </Box>
    </Link>
  )
}
