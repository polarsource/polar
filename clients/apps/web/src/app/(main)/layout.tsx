import "../../styles/globals.css";

import { CookieConsent } from "@/components/Privacy/CookieConsent";
import SandboxBanner from "@/components/Sandbox/SandboxBanner";
import { SessionRefreshModal } from "@/components/SessionRefresh/SessionRefreshModal";
import { getExperimentNames } from "@/experiments";
import { getDistinctId } from "@/experiments/distinct-id";
import { ExperimentProvider } from "@/experiments/ExperimentProvider";
import { getExperiments } from "@/experiments/server";
import { CONFIG } from "@/utils/config";
import { GOOGLE_ANALYTICS_CONSENT_DEFAULT_SCRIPT } from "@/utils/googleAnalyticsConsent";
import { headers } from "next/headers";
import { Metadata, Viewport } from "next/types";
import {
  PolarMotionProvider,
  PolarNuqsProvider,
  PolarPostHogProvider,
  PolarQueryClientProvider,
  PolarThemeProvider,
} from "../providers";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export async function generateMetadata(): Promise<Metadata> {
  const baseMetadata: Metadata = {
    title: {
      template: "%s | Polar",
      default: "Polar",
    },
    description: "A billing platform for the intelligence era",
    openGraph: {
      images: "https://polar.sh/assets/brand/polar_og.jpg",
      type: "website",
      siteName: "Polar",
      title: "Polar | A billing platform for the intelligence era",
      description:
        "Create digital products and SaaS billing with flexible pricing models and seamless payment processing.",
      locale: "en_US",
    },
    twitter: {
      images: "https://polar.sh/assets/brand/polar_og.jpg",
      card: "summary_large_image",
      title: "Polar | A billing platform for the intelligence era",
      description:
        "Create digital products and SaaS billing with flexible pricing models and seamless payment processing.",
    },
    metadataBase: new URL("https://polar.sh/"),
    alternates: {
      canonical: "https://polar.sh/",
    },
  };

  if (CONFIG.IS_SANDBOX) {
    return {
      ...baseMetadata,
      robots: {
        index: false,
        follow: false,
        googleBot: {
          index: false,
          follow: false,
        },
      },
    };
  }

  return {
    ...baseMetadata,
    robots: {
      index: true,
      follow: true,
      googleBot: {
        index: true,
        follow: true,
        "max-video-preview": -1,
        "max-image-preview": "large",
        "max-snippet": -1,
      },
    },
  };
}

export default async function MainLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const headersList = await headers();
  const countryCode = headersList.get("x-vercel-ip-country");
  const distinctId = await getDistinctId();
  const experimentVariants = await getExperiments(getExperimentNames(), {
    distinctId,
  });

  return (
    <html
      lang="en"
      translate="no"
      suppressHydrationWarning
      className="antialiased"
    >
      <head>
        {CONFIG.GOOGLE_ANALYTICS_ID && (
          <script
            // oxlint-disable-next-line react/no-danger
            dangerouslySetInnerHTML={{
              __html: GOOGLE_ANALYTICS_CONSENT_DEFAULT_SCRIPT,
            }}
          />
        )}
        {CONFIG.ENVIRONMENT === "development" ? (
          <link href="/favicon-dev.png" rel="icon" />
        ) : (
          <link href="/favicon.png" rel="icon" />
        )}
      </head>
      <body style={{ textRendering: "optimizeLegibility" }}>
        <ExperimentProvider experiments={experimentVariants}>
          <PolarPostHogProvider>
            <PolarQueryClientProvider>
              <PolarNuqsProvider>
                <PolarMotionProvider>
                  {CONFIG.IS_SANDBOX && <SandboxBanner />}
                  <SessionRefreshModal />
                  <PolarThemeProvider>
                    <link
                      rel="preload"
                      href="/fonts/PPNeueMontreal-VariableUpright.woff2"
                      as="font"
                      type="font/woff2"
                      crossOrigin=""
                    />
                    <link
                      rel="preload"
                      href="/fonts/GeistMono-Variable.woff2"
                      as="font"
                      type="font/woff2"
                      crossOrigin=""
                    />
                    <div className="dark:bg-polar-950 h-full bg-white dark:text-white">
                      {children}
                      <CookieConsent countryCode={countryCode} />
                    </div>
                  </PolarThemeProvider>
                </PolarMotionProvider>
              </PolarNuqsProvider>
            </PolarQueryClientProvider>
          </PolarPostHogProvider>
        </ExperimentProvider>
      </body>
    </html>
  );
}
