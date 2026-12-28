import { Text } from '@polar-sh/orbit'
import { TitledGround } from './ground'
import { Panels, type Panel } from './Panels'

const PRIMITIVES: Panel[] = [
  {
    name: 'Versioning',
    body: 'Every pricing change, kept as a version you can review.',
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

/** What makes a new price safe to ship. */
export const Primitives = () => (
  <TitledGround
    large
    id="primitives"
    title={
      <>
        Change pricing{' '}
        <span className="block text-[#8a8b8d]">with confidence</span>
      </>
    }
    body={
      <Text variant="body" as="p" color="inherit" wrap="pretty">
        Every change is a version. Existing customers keep what they bought.
      </Text>
    }
  >
    <Panels panels={PRIMITIVES} columns={2} />
  </TitledGround>
)
