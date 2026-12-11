import '../styles/globals.css'

import LandingLayout from '@/components/Landing/LandingLayout'
import { NotFound } from '@/components/Landing/NotFound'
import SandboxBanner from '@/components/Sandbox/SandboxBanner'
import { CONFIG } from '@/utils/config'
import { Metadata } from 'next/types'
import { Suspense } from 'react'
import {
  PolarMotionProvider,
  PolarNuqsProvider,
  PolarPostHogProvider,
  PolarQueryClientProvider,
  PolarThemeProvider,
} from './providers'

export const metadata: Metadata = {
  title: 'Page not found | Polar',
  robots: { index: false, follow: false },
}

export default function GlobalNotFound() {
  // oxlint-disable-next-line react/purity -- server component: renders once per request, never re-renders on the client
  const year = new Date().getFullYear()
  return (
    <html
      lang="en"
      translate="no"
      suppressHydrationWarning
      className="antialiased"
    >
      <head>
        <link
          href={
            CONFIG.ENVIRONMENT === 'development'
              ? '/favicon-dev.png'
              : '/favicon.png'
          }
          rel="icon"
        />
      </head>
      <body style={{ textRendering: 'optimizeLegibility' }}>
        <PolarPostHogProvider>
          <PolarQueryClientProvider>
            <PolarNuqsProvider>
              <PolarMotionProvider>
                {CONFIG.IS_SANDBOX && <SandboxBanner />}
                <Suspense>
                  <PolarThemeProvider>
                    <LandingLayout year={year}>
                      <NotFound />
                    </LandingLayout>
                  </PolarThemeProvider>
                </Suspense>
              </PolarMotionProvider>
            </PolarNuqsProvider>
          </PolarQueryClientProvider>
        </PolarPostHogProvider>
      </body>
    </html>
  )
}
