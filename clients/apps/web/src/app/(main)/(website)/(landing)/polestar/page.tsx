import { PolestarPage } from '@/components/Landing/polestar/PolestarPage'
import { Metadata } from 'next'

const title = 'Our Polestar'
const description =
  'You build the product. Polar runs your business. Our vision for how businesses will operate, from manual to self-driving.'
const image = 'https://polar.sh/assets/brand/polar_og.jpg'

export const metadata: Metadata = {
  title,
  description,
  openGraph: {
    title,
    description,
    siteName: 'Polar',
    type: 'website',
    images: [{ url: image, width: 1200, height: 630 }],
  },
  twitter: {
    card: 'summary_large_image',
    title,
    description,
    images: [image],
  },
}

export default function Page() {
  return <PolestarPage />
}
