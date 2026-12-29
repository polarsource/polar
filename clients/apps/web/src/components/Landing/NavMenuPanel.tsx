'use client'

import { Text } from '@polar-sh/orbit'
import { AnimatePresence, useReducedMotion } from 'motion/react'
import * as m from 'motion/react-m'
import Link from 'next/link'
import { useEffect, useRef, useState } from 'react'
import type { NavMenu } from './desktopNavigation'
import { NavCommands } from './NavCommands'
import { NavSpotlight } from './NavSpotlight'

const EASE = [0.22, 1, 0.36, 1] as const

/** The height of whatever is in the panel, so it can grow and shrink between menus. */
const useHeight = () => {
  const ref = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState(0)

  useEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new ResizeObserver(() => setHeight(element.offsetHeight))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  return { ref, height }
}

/** What the menu is about, and under it its links in columns of the page's own grid. */
const Contents = ({
  menu,
  onFollow,
}: {
  menu: NavMenu
  onFollow: () => void
}) => (
  <div className="mx-auto flex w-full max-w-7xl flex-col gap-12 pt-10 pb-14 [&_span]:font-medium!">
    <div className="flex flex-col">
      <span className="text-[#8a8b8d]">
        <Text variant="heading-xxs" as="span" color="inherit">
          {menu.title}
        </Text>
      </span>
      <Text variant="heading-xxs" as="span" color="inherit">
        {menu.tagline}
      </Text>
    </div>
    <div className="grid grid-cols-3 gap-x-8 lg:grid-cols-4 xl:grid-cols-[repeat(3,12rem)_1fr] xl:gap-x-12">
      {menu.sections.map(({ title, items }) => (
        <div key={title} className="flex flex-col gap-3.5">
          <span className="text-[#8a8b8d]">
            <Text variant="body" as="span" color="inherit">
              {title}
            </Text>
          </span>
          <ul className="-my-1.5 -ml-2.5 flex flex-col gap-0.5">
            {items.map(({ label, href, target }) => (
              <li key={label}>
                <Link
                  href={href}
                  target={target}
                  onClick={onFollow}
                  className="block rounded-[10px] px-2.5 py-1.5 transition-colors duration-150 hover:bg-[#f4f4f4] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
                >
                  <Text variant="body" as="span" color="inherit">
                    {label}
                  </Text>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <div className="col-start-4 flex flex-col gap-3.5 max-xl:hidden">
        <span className="text-[#8a8b8d]">
          <Text variant="body" as="span" color="inherit">
            Spotlight
          </Text>
        </span>
        {Array.isArray(menu.spotlight) ? (
          <NavCommands commands={menu.spotlight} />
        ) : (
          <NavSpotlight spotlight={menu.spotlight} onFollow={onFollow} />
        )}
      </div>
    </div>
  </div>
)

const Sheet = ({
  menu,
  still,
  onFollow,
}: {
  menu: NavMenu
  still: boolean
  onFollow: () => void
}) => {
  const { ref, height } = useHeight()

  return (
    <m.div
      id="site-menu"
      variants={{
        shut: (now: boolean) => ({
          height: 0,
          transition: { duration: now || still ? 0 : 0.35, ease: EASE },
        }),
        open: {
          height,
          transition: { duration: still ? 0 : 0.5, ease: EASE },
        },
      }}
      initial="shut"
      animate="open"
      exit="shut"
      className="absolute inset-x-0 top-full -mt-px overflow-hidden bg-white px-12 text-[#111112]"
    >
      <div ref={ref}>
        <m.div
          key={menu.id}
          initial={{ opacity: 0, y: still ? 0 : -6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: EASE }}
        >
          <Contents menu={menu} onFollow={onFollow} />
        </m.div>
      </div>
    </m.div>
  )
}

/** The open menu, let down from the bar across the whole page, with the page dimmed behind it. */
export const NavMenuPanel = ({
  menu,
  followed,
  onFollow,
}: {
  menu?: NavMenu
  /** Closed by a link in it, and so without a word. */
  followed: boolean
  onFollow: () => void
}) => {
  const still = useReducedMotion() ?? false

  return (
    <AnimatePresence custom={followed}>
      {menu ? (
        <m.div
          key="dim"
          variants={{
            shut: (now: boolean) => ({
              opacity: 0,
              transition: { duration: now ? 0 : 0.35 },
            }),
            open: { opacity: 1, transition: { duration: 0.35 } },
          }}
          initial="shut"
          animate="open"
          exit="shut"
          className="pointer-events-none fixed inset-0 -z-10 bg-black/10"
        />
      ) : null}
      {menu ? (
        <Sheet key="sheet" menu={menu} still={still} onFollow={onFollow} />
      ) : null}
    </AnimatePresence>
  )
}
