import '../../styles/globals.css'

import SandboxBanner from '@/components/Sandbox/SandboxBanner'
import { CONFIG } from '@/utils/config'
import { isDarkEmbedRequestPath } from '@/utils/embed'
import { POLAR_REQUEST_PATH_HEADER } from '@/utils/login'
import { headers } from 'next/headers'
import { Metadata, Viewport } from 'next/types'
import { PolarPostHogProvider, PolarQueryClientProvider } from '../providers'

export const metadata: Metadata = {
  robots: { index: false, follow: false },
}

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
}

export default async function CheckoutRootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const requestPath = (await headers()).get(POLAR_REQUEST_PATH_HEADER)

  return (
    <html
      lang="en"
      translate="no"
      suppressHydrationWarning
      className={
        isDarkEmbedRequestPath(requestPath) ? 'dark antialiased' : 'antialiased'
      }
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
        <link
          rel="preload"
          href="https://js.stripe.com/clover/stripe.js"
          as="script"
        />
        <link
          rel="preload"
          href="/fonts/PPNeueMontreal-VariableUpright.woff2"
          as="font"
          type="font/woff2"
          crossOrigin=""
        />
      </head>
      <body style={{ textRendering: 'optimizeLegibility' }}>
        <PolarPostHogProvider>
          <PolarQueryClientProvider>
            {CONFIG.IS_SANDBOX && <SandboxBanner />}
            {children}
          </PolarQueryClientProvider>
        </PolarPostHogProvider>
      </body>
    </html>
  )
}
