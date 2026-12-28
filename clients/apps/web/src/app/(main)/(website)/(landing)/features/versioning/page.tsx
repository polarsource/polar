import { VersioningPage } from '@/components/Landing/features/VersioningPage'
import { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Versioning',
  description:
    'Keep your pricing in a config file and publish every change as a version. Review the difference first, and existing customers stay on the version they bought.',
  keywords:
    'pricing versions, billing config, pricing as code, catalog versioning, ai billing',
  openGraph: {
    siteName: 'Polar',
    type: 'website',
    images: [
      {
        url: 'https://polar.sh/assets/brand/polar_og.jpg',
        width: 1200,
        height: 630,
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    images: [
      {
        url: 'https://polar.sh/assets/brand/polar_og.jpg',
        width: 1200,
        height: 630,
        alt: 'Polar',
      },
    ],
  },
}

export default function Page() {
  return <VersioningPage />
}
