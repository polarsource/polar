import { Metadata } from 'next'
import LandingPage from '../../../../components/Landing/LandingPage'
export const metadata: Metadata = {
  title: 'Financial primitives for autonomous businesses',
  description:
    'Billing is a side effect of usage. You build the product, Polar runs the billing. Metering, billing, cost insights and global payments, with tax handled for you.',
  keywords:
    'usage-based billing, usage billing, metering, AI billing, LLM billing, token metering, credits, cost insights, pricing as code, merchant of record, AI startups',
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
  return <LandingPage />
}
