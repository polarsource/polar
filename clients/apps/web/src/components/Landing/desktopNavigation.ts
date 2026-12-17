export interface NavMenuLink {
  label: string
  href: string
  target?: '_blank'
}

export interface NavMenuSection {
  title: string
  items: NavMenuLink[]
}

export interface NavMenu {
  id: string
  title: string
  featured: NavMenuSection
  sections: NavMenuSection[]
}

export const navMenus: NavMenu[] = [
  {
    id: 'features',
    title: 'Features',
    featured: {
      title: 'Explore Features',
      items: [
        { label: 'Usage Billing', href: '/features/usage-billing' },
        { label: 'Subscriptions', href: '/features/subscriptions' },
        { label: 'Merchant of Record', href: '/features/merchant-of-record' },
      ],
    },
    sections: [
      {
        title: 'More Features',
        items: [
          { label: 'Seats', href: '/features/seats' },
          { label: 'Credits', href: '/features/credits' },
          { label: 'Trials', href: '/features/trials' },
          { label: 'Discounts', href: '/features/discounts' },
          { label: 'Cost Insights', href: '/features/cost-insights' },
          { label: 'Finance', href: '/features/finance' },
          { label: 'Versioning', href: '/features/versioning' },
        ],
      },
    ],
  },
  {
    id: 'docs',
    title: 'Docs',
    featured: {
      title: 'Explore Docs',
      items: [
        { label: 'Integrate', href: '/integrate' },
        {
          label: 'Documentation',
          href: 'https://polar.sh/docs',
          target: '_blank',
        },
      ],
    },
    sections: [
      {
        title: 'Integrate',
        items: [
          {
            label: 'API',
            href: '/docs/api-reference',
            target: '_blank',
          },
          {
            label: 'SDK',
            href: '/docs/integrate/sdk/introduction',
            target: '_blank',
          },
          {
            label: 'MCP',
            href: '/docs/integrate/mcp',
            target: '_blank',
          },
          {
            label: 'Framework Adapters',
            href: '/docs/integrate/sdk/adapters/introduction',
            target: '_blank',
          },
        ],
      },
      {
        title: 'Features',
        items: [
          {
            label: 'Products & Subscriptions',
            href: '/docs/features/products',
            target: '_blank',
          },
          {
            label: 'Checkouts',
            href: '/docs/features/checkout/links',
            target: '_blank',
          },
          {
            label: 'Usage Billing',
            href: '/docs/concepts/usage',
            target: '_blank',
          },
          {
            label: 'Benefits',
            href: '/docs/features/benefits/introduction',
            target: '_blank',
          },
          {
            label: 'Finance & Payouts',
            href: '/docs/features/finance/payouts',
            target: '_blank',
          },
        ],
      },
    ],
  },
]

interface NavBarLink extends NavMenuLink {
  /** Gives way on a tablet, where the footer still has it. */
  wideOnly?: boolean
}

/** The links after the menus. */
export const navLinks: NavBarLink[] = [
  { label: 'Pricing', href: '/#pricing' },
  { label: 'Security', href: '/docs/security', target: '_blank' },
  { label: 'Blog', href: '/blog' },
  { label: 'Company', href: '/company', wideOnly: true },
]
