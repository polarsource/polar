import { Text } from '@polar-sh/orbit'
import { TitledGround } from './ground'
import { Panels, type Panel } from './Panels'

const PRIMITIVES: Panel[] = [
  {
    name: 'Worldwide billing',
    body: 'Cards, wallets and local methods, with tax handled.',
    render: '/assets/landing/renders/card.webp',
    position: '50% 42%',
    href: '/features/merchant-of-record',
  },
  {
    name: 'Meters',
    body: 'Every token and agent run, counted as it happens.',
    render: '/assets/landing/renders/meters.webp',
    position: '50% 60%',
    href: '/features/meters',
  },
  {
    name: 'Margins',
    body: 'What you keep, for every customer, plan and model.',
    render: '/assets/landing/renders/margins.webp',
    position: '50% 38%',
    href: '/features/cost-insights',
  },
  {
    name: 'Versioning',
    body: 'Change your pricing. Existing customers keep theirs.',
    render: '/assets/landing/renders/versions.webp',
    position: '50% 12%',
    busy: true,
    href: '/features/versioning',
  },
  {
    name: 'Simulations',
    body: 'A new price, tried on real usage before it ships.',
    render: '/assets/landing/renders/simulations.webp',
    position: '50% 38%',
    href: '/field-guide',
    soon: true,
  },
  {
    name: 'Guardrails',
    body: 'A floor for every margin, held while agents run.',
    render: '/assets/landing/renders/guardrails.webp',
    position: '50% 68%',
    href: '/field-guide#early-access',
    soon: true,
  },
]

/** What Polar is, beside the primitives it is made of. */
export const Primitives = () => (
  <TitledGround
    id="primitives"
    ruled={false}
    className="pt-0 md:pt-0"
    title={
      <>
        Financial primitives{' '}
        <span className="block text-[#8a8b8d]">for autonomous businesses</span>
      </>
    }
    body={
      <Text variant="body" as="p" color="inherit" wrap="pretty">
        See what you earn, then change it with confidence.
      </Text>
    }
  >
    <Panels panels={PRIMITIVES} columns={2} />
  </TitledGround>
)
