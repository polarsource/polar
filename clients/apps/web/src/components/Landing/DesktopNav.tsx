'use client'

import { AuthModal } from '@/components/Auth/AuthModal'
import GetStartedButton from '@/components/Auth/GetStartedButton'
import { PolarLogotype } from '@/components/Layout/Public/PolarLogotype'
import { useModal } from '@/components/Modal/useModal'
import { usePostHog } from '@/hooks/posthog'
import { ArrowOutwardOutlined } from '@polar-sh/orbit/icons'
import { Button, Grid, Heading, Modal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import * as m from 'motion/react-m'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { NavLink, navPill } from './NavLink'
import { NavMenu, NavMenuLink, navMenus } from './desktopNavigation'

export const LandingPageDesktopNavigation = () => {
  const posthog = usePostHog()
  const { isShown: isModalShown, hide: hideModal, show: showModal } = useModal()
  const pathname = usePathname()
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)

  const onLoginClick = () => {
    posthog.capture('global:user:login:click')
    showModal()
  }

  const openMenu = navMenus.find((menu) => menu.id === openMenuId)
  const closeMenu = () => setOpenMenuId(null)

  return (
    <Box
      as="nav"
      display={{ base: 'none', md: 'flex' }}
      position="relative"
      width="100%"
      flexDirection="column"
      alignItems="center"
      paddingVertical="l"
      paddingHorizontal="3xl"
      backgroundColor="background-primary"
      onMouseLeave={closeMenu}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          closeMenu()
        }
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          closeMenu()
        }
      }}
    >
      <Box
        position="relative"
        width="100%"
        maxWidth="80rem"
        alignItems="center"
        justifyContent="between"
      >
        <PolarLogotype logoVariant="logotype" size={76} href="/" />
        {/* the links sit at the true centre, whatever the widths either side */}
        <div className="absolute left-1/2 -translate-x-1/2">
          <Box as="ul" alignItems="center" columnGap="none">
            {navMenus.map((menu) => (
              <Box as="li" key={menu.id}>
                <NavMenuTrigger
                  menu={menu}
                  isOpen={openMenuId === menu.id}
                  onOpen={() => setOpenMenuId(menu.id)}
                  pathname={pathname}
                />
              </Box>
            ))}
            <Box as="li" onMouseEnter={closeMenu}>
              <NavLink href="/blog" pill>
                Blog
              </NavLink>
            </Box>
            <Box as="li" onMouseEnter={closeMenu}>
              <NavLink href="/company" pill>
                Company
              </NavLink>
            </Box>
          </Box>
        </div>

        <Box alignItems="center" columnGap="l">
          <Button
            onClick={onLoginClick}
            variant="ghost"
            className="rounded-full"
          >
            Sign in
          </Button>
          <GetStartedButton size="default" condensed />
        </Box>
      </Box>

      {openMenu && <NavMenuPanel menu={openMenu} onNavigate={closeMenu} />}

      <Modal
        title="Sign in"
        isShown={isModalShown}
        hide={hideModal}
        modalContent={<AuthModal />}
        className="lg:w-full lg:max-w-[480px]"
      />
    </Box>
  )
}

const NavMenuTrigger = ({
  menu,
  isOpen,
  onOpen,
  pathname,
}: {
  menu: NavMenu
  isOpen: boolean
  onOpen: () => void
  pathname: string
}) => {
  return (
    <Box
      aria-expanded={isOpen}
      onMouseEnter={onOpen}
      onFocus={onOpen}
      cursor="pointer"
      color={{
        base:
          isOpen || menu.isActive?.(pathname)
            ? 'text-primary'
            : 'text-secondary',
        hover: 'text-primary',
      }}
      transitionProperty="colors"
      transitionDuration="fast"
      {...navPill(isOpen)}
    >
      <Text fontSize={3} textWrap="pretty" color="inherit">
        {menu.title}
      </Text>
    </Box>
  )
}

const NavMenuPanel = ({
  menu,
  onNavigate,
}: {
  menu: NavMenu
  onNavigate: () => void
}) => (
  <Box
    position="absolute"
    top="100%"
    left={0}
    right={0}
    flexDirection="column"
    alignItems="center"
    backgroundColor="background-primary"
    borderBottomWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    paddingTop="2xl"
    paddingBottom="3xl"
    paddingHorizontal="3xl"
  >
    <m.div
      style={{ width: '100%', display: 'flex', justifyContent: 'center' }}
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.15, ease: 'easeOut' }}
    >
      <Grid
        width="100%"
        maxWidth="80rem"
        templateColumns="repeat(2, 1fr)"
        gap="l"
      >
        <Box flexDirection="column" alignItems="start" rowGap="l">
          <Text fontSize={3} textWrap="pretty" color="text-secondary">
            {menu.featured.title}
          </Text>
          <Box flexDirection="column" alignItems="start" rowGap="m">
            {menu.featured.items.map((item) => (
              <PanelLink
                key={item.href + item.label}
                item={item}
                onNavigate={onNavigate}
                featured
              />
            ))}
          </Box>
        </Box>
        <Grid templateColumns="repeat(2, 1fr)" columnGap="l" rowGap="3xl">
          {menu.sections.map((section) => (
            <Box
              key={section.title}
              flexDirection="column"
              alignItems="start"
              rowGap="l"
            >
              <Text fontSize={3} textWrap="pretty" color="text-secondary">
                {section.title}
              </Text>
              <Box as="ul" flexDirection="column" alignItems="start" rowGap="s">
                {section.items.map((item) => (
                  <Box as="li" key={item.href + item.label}>
                    <PanelLink item={item} onNavigate={onNavigate} />
                  </Box>
                ))}
              </Box>
            </Box>
          ))}
        </Grid>
      </Grid>
    </m.div>
  </Box>
)

const PanelLink = ({
  item,
  onNavigate,
  featured,
}: {
  item: NavMenuLink
  onNavigate: () => void
  featured?: boolean
}) => (
  <Link href={item.href} target={item.target} onClick={onNavigate}>
    <Box
      as="span"
      display="inline-flex"
      alignItems="center"
      columnGap="s"
      color={{ base: 'text-primary', hover: 'text-secondary' }}
      transitionProperty="colors"
      transitionDuration="fast"
    >
      <Heading as="span" size={featured ? 'm' : 'xxs'} color="inherit">
        {item.label}
      </Heading>
      {featured && item.target === '_blank' && (
        <ArrowOutwardOutlined fontSize="large" />
      )}
    </Box>
  </Link>
)
