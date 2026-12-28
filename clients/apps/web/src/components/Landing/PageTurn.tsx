'use client'

import { usePathname, useRouter } from 'next/navigation'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { riseIn } from './riseIn'

/** The parts of the site under the landing layout. Anything else is another app or another layout, and loads as usual. */
const SITE = new Set([
  '',
  'blog',
  'brand',
  'company',
  'customers',
  'features',
  'integrate',
  'legal',
  'polestar',
  'pricing',
  'resources',
  'startup-program',
])

/** The old page is frozen while the next one loads, so a slow page gives up on the turn and just appears. */
const PATIENCE = 1500

const isOnSite = (pathname: string) => SITE.has(pathname.split('/')[1])

const canTurn = () =>
  'startViewTransition' in document &&
  !window.matchMedia('(prefers-reduced-motion: reduce)').matches

const destination = (event: MouseEvent) => {
  if (event.defaultPrevented || event.button !== 0) return
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  if (!(event.target instanceof Element)) return
  const anchor = event.target.closest('a')
  if (!anchor?.href || anchor.hasAttribute('download')) return
  if (anchor.target && anchor.target !== '_self') return
  const url = new URL(anchor.href)
  if (url.origin !== window.location.origin) return
  if (url.pathname === window.location.pathname) return
  if (!isOnSite(url.pathname)) return
  return url.pathname + url.search + url.hash
}

/** Turns the page on every link within the site: the old one sinks back while the next one slides up over it, both under a top bar that stays put. */
export const PageTurn = () => {
  const router = useRouter()
  const pathname = usePathname()
  const arrive = useRef<(() => void) | null>(null)
  const shown = useRef(pathname)

  useLayoutEffect(() => {
    shown.current = pathname
    arrive.current?.()
    arrive.current = null
  }, [pathname])

  useEffect(() => {
    const turnTo = (navigate: () => void) => {
      const root = document.documentElement
      const nav = document.querySelector('[data-site-nav]')
      root.style.setProperty('--site-nav', `${nav?.clientHeight ?? 0}px`)
      root.dataset.pageTurn = ''
      const turn = document.startViewTransition(
        () =>
          new Promise<void>((resolve) => {
            arrive.current = resolve
            navigate()
          }),
      )
      const timer = window.setTimeout(() => {
        turn.skipTransition()
        arrive.current?.()
      }, PATIENCE)
      turn.updateCallbackDone.finally(() => window.clearTimeout(timer))
      turn.ready.then(
        () => {
          const page = document.querySelector('[data-site-page]')
          if (page) riseIn(page)
        },
        () => {},
      )
      turn.finished.finally(() => {
        delete root.dataset.pageTurn
      })
    }

    const onClick = (event: MouseEvent) => {
      const href = destination(event)
      if (!href || !canTurn()) return
      // A link leaves a handled click alone, but its own onClick still runs.
      event.preventDefault()
      turnTo(() => router.push(href))
    }

    /** Back and forward are held from the router until the old page is captured, then handed on. */
    let handedOn = false
    const onPopState = (event: PopStateEvent) => {
      if (handedOn || event.hasUAVisualTransition || !canTurn()) return
      const { pathname: next } = window.location
      if (next === shown.current || !isOnSite(next)) return
      event.stopImmediatePropagation()
      const { state } = event
      turnTo(() => {
        handedOn = true
        window.dispatchEvent(new PopStateEvent('popstate', { state }))
        handedOn = false
      })
    }

    document.addEventListener('click', onClick, { capture: true })
    window.addEventListener('popstate', onPopState, { capture: true })
    return () => {
      document.removeEventListener('click', onClick, { capture: true })
      window.removeEventListener('popstate', onPopState, { capture: true })
      arrive.current?.()
    }
  }, [router])

  return null
}
