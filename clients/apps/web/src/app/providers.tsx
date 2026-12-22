'use client'

import { cookieConsentGiven } from '@/components/Privacy/CookieConsent'
import { DISTINCT_ID_COOKIE } from '@/experiments/constants'
import { getQueryClient } from '@/utils/api/query'
import { CONFIG } from '@/utils/config'
import { redactClaimTokens } from '@/utils/telemetry'
import { QueryClientProvider } from '@tanstack/react-query'
import { domAnimation, LazyMotion } from 'motion/react'
import { ThemeProvider } from 'next-themes'
import { usePathname, useSearchParams } from 'next/navigation'
import { NuqsAdapter } from 'nuqs/adapters/next/app'
import posthog from 'posthog-js'
import { PostHogProvider } from 'posthog-js/react'
import {
  createContext,
  PropsWithChildren,
  useContext,
  useEffect,
  useState,
} from 'react'

if (typeof window !== 'undefined' && CONFIG.POSTHOG_TOKEN) {
  const distinctId = document.cookie
    .split('; ')
    .find((row) => row.startsWith(`${DISTINCT_ID_COOKIE}=`))
    ?.split('=')[1]

  posthog.init(CONFIG.POSTHOG_TOKEN, {
    ui_host: 'https://us.i.posthog.com',
    api_host: '/ingest',
    // Vercel 308-redirects trailing-slash paths (vercel.json trailingSlash: false)
    rewriteRequestPath: (url) => {
      url.pathname = url.pathname.replace(/\/$/, '')
      return url
    },
    defaults: '2025-05-24', // enables automatic pageview tracking
    persistence: cookieConsentGiven() === 'yes' ? 'localStorage' : 'memory',
    bootstrap: distinctId ? { distinctID: distinctId } : undefined,
    disable_surveys: true,
    before_send: (event) => redactClaimTokens(event),
  })
}

export function PolarPostHogProvider({
  children,
}: {
  children: React.ReactNode
}) {
  return <PostHogProvider client={posthog}>{children}</PostHogProvider>
}

const FORCED_LIGHT_PREFIXES = [
  '/polestar',
  '/pricing',
  '/features',
  '/integrate',
  '/customers',
  '/blog',
  '/resources',
  '/company',
  '/brand',
  '/startup-program',
  '/legal',
  '/midday/portal',
  '/field-guide',
]

const isForcedLightPath = (pathname: string): boolean =>
  pathname === '/' ||
  FORCED_LIGHT_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  )

const ForceLightContext = createContext<(forced: boolean) => void>(() => {})

/** Forces the light theme while it is on the page, for pages whose path is not enough to tell. */
export const ForceLightTheme = () => {
  const setForced = useContext(ForceLightContext)
  useEffect(() => {
    setForced(true)
    return () => setForced(false)
  }, [setForced])
  return null
}

export function PolarThemeProvider({
  children,
  forceTheme,
}: {
  children: React.ReactNode
  forceTheme?: 'light' | 'dark'
}) {
  const pathname = usePathname()
  const searchParams = useSearchParams()
  const theme = searchParams.get('theme')

  const [forcedByPage, setForcedByPage] = useState(false)

  const forcedTheme =
    forcedByPage || isForcedLightPath(pathname) ? 'light' : forceTheme

  return (
    <ThemeProvider
      defaultTheme="system"
      enableSystem
      attribute="class"
      forcedTheme={theme ?? forcedTheme}
    >
      <ForceLightContext value={setForcedByPage}>{children}</ForceLightContext>
    </ThemeProvider>
  )
}

export function PolarQueryClientProvider({
  children,
}: {
  children: React.ReactNode
}) {
  const queryClient = getQueryClient()

  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

export function PolarNuqsProvider({ children }: PropsWithChildren) {
  return <NuqsAdapter>{children}</NuqsAdapter>
}

export function PolarMotionProvider({ children }: PropsWithChildren) {
  return (
    <LazyMotion features={domAnimation} strict>
      {children}
    </LazyMotion>
  )
}
