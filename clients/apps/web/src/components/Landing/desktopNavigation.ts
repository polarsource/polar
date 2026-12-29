export interface NavMenuLink {
  label: string
  href: string
  target?: '_blank'
}

export interface NavMenuSection {
  title: string
  items: NavMenuLink[]
}

export interface NavMenuSpotlight {
  name: string
  body: string
  href: string
  /** One of the landing page's renders on a pale card, or photos of the team. */
  picture: { render: string } | { team: true }
}

export interface NavMenuCommand {
  name: string
  command: string
}

export interface NavMenu {
  id: string
  title: string
  /** What the menu is about, in a few words. */
  tagline: string
  /** A page worth a picture, or commands to copy. */
  spotlight: NavMenuSpotlight | NavMenuCommand[]
  sections: NavMenuSection[]
}

const docs = (label: string, path: string): NavMenuLink => ({
  label,
  href: `/docs${path}`,
  target: '_blank',
})

export const navMenus: NavMenu[] = [
  {
    id: 'features',
    title: 'Features',
    tagline: 'Usage, billing and payments in one place',
    spotlight: {
      name: 'Cost Insights',
      body: 'Know what every customer is worth',
      href: '/features/cost-insights',
      picture: { render: 'margins' },
    },
    sections: [
      {
        title: 'Billing',
        items: [
          { label: 'Usage Billing', href: '/features/usage-billing' },
          { label: 'Subscriptions', href: '/features/subscriptions' },
          { label: 'Seats', href: '/features/seats' },
          { label: 'Credits', href: '/features/credits' },
        ],
      },
      {
        title: 'Pricing',
        items: [
          { label: 'Versioning', href: '/features/versioning' },
          { label: 'Trials', href: '/features/trials' },
          { label: 'Discounts', href: '/features/discounts' },
        ],
      },
      {
        title: 'Money',
        items: [
          { label: 'Merchant of Record', href: '/features/merchant-of-record' },
          { label: 'Cost Insights', href: '/features/cost-insights' },
          { label: 'Finance', href: '/features/finance' },
        ],
      },
    ],
  },
  {
    id: 'docs',
    title: 'Docs',
    tagline: 'Everything you need to build with Polar',
    spotlight: [
      {
        name: 'Install the CLI',
        command: 'curl -fsSL https://polar.sh/install.sh | bash',
      },
      { name: 'Set up your agent', command: 'polar agent setup' },
    ],
    sections: [
      {
        title: 'Start',
        items: [
          { label: 'Integrate', href: '/integrate' },
          {
            label: 'Documentation',
            href: 'https://polar.sh/docs',
            target: '_blank',
          },
        ],
      },
      {
        title: 'Tools',
        items: [
          docs('API', '/api-reference'),
          docs('SDK', '/integrate/sdk/introduction'),
          docs('MCP', '/integrate/mcp'),
          docs('Framework Adapters', '/integrate/sdk/adapters/introduction'),
        ],
      },
      {
        title: 'Guides',
        items: [
          docs('Products & Subscriptions', '/features/products'),
          docs('Checkouts', '/features/checkout/links'),
          docs('Usage Billing', '/concepts/usage'),
          docs('Benefits', '/features/benefits/introduction'),
          docs('Finance & Payouts', '/features/finance/payouts'),
        ],
      },
    ],
  },
  {
    id: 'company',
    title: 'Company',
    tagline: 'The foundation for autonomous AI companies',
    spotlight: {
      name: 'Meet the team',
      body: 'The people behind Polar',
      href: '/company',
      picture: { team: true },
    },
    sections: [
      {
        title: 'About us',
        items: [
          { label: 'About Polar', href: '/company' },
          { label: 'Our Polestar', href: '/polestar' },
          { label: 'Blog', href: '/blog' },
        ],
      },
      {
        title: 'Follow along',
        items: [
          {
            label: 'GitHub',
            href: 'https://github.com/polarsource',
            target: '_blank',
          },
          {
            label: 'X / Twitter',
            href: 'https://x.com/polar_sh',
            target: '_blank',
          },
        ],
      },
    ],
  },
]
