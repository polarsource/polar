import { SecurityPage } from '@/components/Landing/resources/SecurityPage'
import { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Security',
  description:
    'How Polar protects your billing data, and where our SOC 2 and ISO/IEC 27001:2022 audits stand.',
  keywords:
    'security, compliance, SOC 2, ISO 27001, PCI DSS, single sign-on, SSO, access control',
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
  return <SecurityPage />
}
