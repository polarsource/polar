import { StaticImage } from '@/components/Image/StaticImage'
import { Text } from '@polar-sh/orbit'
import { Ground, PageLink } from './ground'

const PIECES = [
  {
    name: 'Usage',
    body: 'See everything your customers use, the moment they use it.',
    render: '/assets/landing/renders/meters.webp',
    href: '/features/meters',
  },
  {
    name: 'Payments',
    body: 'Subscriptions, credits and usage, charged worldwide with tax handled.',
    render: '/assets/landing/renders/card.webp',
    href: '/features/merchant-of-record',
  },
  {
    name: 'Intelligence',
    body: 'Know what you earn and spend on every customer, plan and model.',
    render: '/assets/landing/renders/margins.webp',
    href: '/features/cost-insights',
  },
]

/** The three things Polar is made of: each picture shown whole, with what it stands for under it. */
export const Core = () => (
  <Ground id="platform">
    <ul className="grid gap-x-6 gap-y-14 md:grid-cols-3">
      {PIECES.map(({ name, body, render, href }) => (
        <li key={name} className="min-w-0">
          <PageLink
            href={href}
            className="group flex flex-col gap-6 rounded-lg outline-offset-4 focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
          >
            <span className="relative block aspect-[23/28] overflow-hidden rounded-lg bg-[#d8d8d8]">
              <StaticImage
                src={render}
                unoptimized
                alt=""
                fill
                sizes="(min-width: 768px) 33vw, 100vw"
                className="object-cover transition-transform duration-1000 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03] motion-reduce:transition-none"
              />
            </span>
            <span className="flex flex-col gap-1.5">
              <Text variant="heading-xxs" as="h3" color="inherit">
                {name}
              </Text>
              <span className="text-[#6b6c6e] *:text-[1.0625rem]! *:leading-[1.45]! md:*:text-[1.125rem]!">
                <Text variant="body" as="p" color="inherit" wrap="wrap">
                  {body}
                </Text>
              </span>
            </span>
          </PageLink>
        </li>
      ))}
    </ul>
  </Ground>
)
