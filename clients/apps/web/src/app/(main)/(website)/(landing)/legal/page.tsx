import { TitledGround } from '@/components/Landing/home/ground'
import { PageHero } from '@/components/Landing/home/PageHero'
import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import { Metadata } from 'next'
import Link from 'next/link'

export const metadata: Metadata = {
  title: 'Legal',
  description: 'Legal documents',
  keywords:
    'legal, privacy, tos, terms of service, merchant of record, saas, digital products, platform, developer, open source, funding, open source, economy',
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

interface LegalDocument {
  title: string
  description: string
  href: string
}

interface LegalGroup {
  title: string
  documents: LegalDocument[]
}

const GROUPS: LegalGroup[] = [
  {
    title: 'Terms',
    documents: [
      {
        title: 'Master Services Terms',
        description: 'Core contractual terms for using Polar as a platform.',
        href: '/legal/master-services-terms',
      },
      {
        title: 'Acceptable Use Policy',
        description: 'Rules and restrictions for using Polar services.',
        href: '/legal/acceptable-use-policy',
      },
      {
        title: 'Checkout Buyer Terms',
        description: 'Terms that apply to buyers purchasing through checkout.',
        href: '/legal/checkout-buyer-terms',
      },
    ],
  },
  {
    title: 'Privacy',
    documents: [
      {
        title: 'Privacy Policy',
        description: 'How Polar collects, uses, and protects personal data.',
        href: '/legal/privacy-policy',
      },
      {
        title: 'Data Processing Addendum',
        description: 'Data protection terms governing processing activities.',
        href: '/legal/data-processing-addendum',
      },
    ],
  },
  {
    title: 'Partners',
    documents: [
      {
        title: 'Sub-processors',
        description:
          'Third-party service providers and affiliates supporting the delivery and operation of the Polar platform.',
        href: '/legal/sub-processors',
      },
      {
        title: 'Payment Processor Partners',
        description: 'Information about payment partners used by Polar.',
        href: '/legal/payment-processor-partners',
      },
    ],
  },
]

const DocumentCard = ({ title, description, href }: LegalDocument) => (
  <li className="flex min-w-0">
    <Link
      href={href}
      prefetch
      className="group flex min-h-44 w-full flex-col justify-between gap-10 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] outline-offset-2 transition-colors hover:bg-[#ebebeb] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
    >
      <span className="flex items-start justify-between gap-6">
        <Text variant="heading-xxs" as="h3" color="inherit">
          {title}
        </Text>
        <span className="pt-1 transition-[translate] group-hover:translate-x-0.5 motion-reduce:transition-none">
          <ArrowRight size={16} />
        </span>
      </span>
      <span className="text-[#6b6c6e]">
        <Text variant="body" as="span" color="inherit" wrap="pretty">
          {description}
        </Text>
      </span>
    </Link>
  </li>
)

export default function Legal() {
  return (
    <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
      <PageHero lead="Legal" title="Terms and policies" />
      {GROUPS.map((group) => (
        <TitledGround key={group.title} title={group.title}>
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {group.documents.map((document) => (
              <DocumentCard key={document.href} {...document} />
            ))}
          </ul>
        </TitledGround>
      ))}
    </article>
  )
}
