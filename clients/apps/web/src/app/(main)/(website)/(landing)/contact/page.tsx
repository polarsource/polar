import { ContactPage } from '@/components/Landing/contact/ContactPage'
import { Metadata } from 'next'
import { Suspense } from 'react'

const title = 'Contact Polar'
const description =
  'Get help with a purchase, check whether you can sell on Polar, talk to sales, or reach support for your Polar account.'

export const metadata: Metadata = {
  title,
  description,
  openGraph: {
    title,
    description,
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
    title,
    description,
    images: ['https://polar.sh/assets/brand/polar_og.jpg'],
  },
}

export default function Page() {
  return (
    <Suspense>
      <ContactPage />
    </Suspense>
  )
}
