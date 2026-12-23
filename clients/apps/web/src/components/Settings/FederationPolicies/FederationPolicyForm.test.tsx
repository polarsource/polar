import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { TooltipProvider } from '@polar-sh/orbit'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { FederationPolicyForm } from './FederationPolicyForm'
import { getFederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicySnippet } from './FederationPolicySnippet'

const organization = { id: 'org-id' } as schemas['Organization']
const { ME, OTHER } = vi.hoisted(() => ({
  ME: 'ad662d9e-06a5-4142-bc8a-13aa64603cb7',
  OTHER: '5b0c6f0e-3f0b-4d53-9a53-0f3f6f5a1c11',
}))
const create = vi.fn()

vi.mock('@/utils/config', () => ({
  CONFIG: { BASE_URL: 'https://sandbox-api.polar.sh', IS_SANDBOX: true },
}))
vi.mock('@/hooks', () => ({
  useAuth: () => ({ currentUser: { id: ME } }),
}))
vi.mock('@/hooks/queries', () => ({
  useCreateFederationPolicy: () => ({ mutateAsync: create }),
  useUpdateFederationPolicy: () => ({}),
  useListOrganizationMembers: () => ({
    data: {
      items: [
        { user_id: ME, email: 'me@acme.com', avatar_url: null },
        { user_id: OTHER, email: 'other@acme.com', avatar_url: null },
      ],
    },
  }),
}))
vi.mock('@/components/SyntaxHighlighterShiki/SyntaxHighlighterClient', () => ({
  SyntaxHighlighterProvider: ({ children }: { children: React.ReactNode }) =>
    children,
  SyntaxHighlighterClient: ({ code }: { code: string }) => <pre>{code}</pre>,
}))

it('defaults the CLI to the signed-in user and shows both SDKs after creation', async () => {
  create.mockImplementation(async (values) => ({
    data: { ...values, organization_id: organization.id },
  }))
  render(
    <FederationPolicyForm organization={organization} onDone={vi.fn()} />,
    { wrapper: TooltipProvider },
  )
  fireEvent.click(screen.getByText('Polar CLI'))
  expect(screen.getByLabelText('Issuer URL')).toHaveValue(CONFIG.BASE_URL)
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByLabelText('Polar user')).toHaveTextContent(
    'me@acme.com (you)',
  )
  expect(screen.getByLabelText('Audience')).toHaveValue(CONFIG.BASE_URL)
  expect(screen.getByLabelText('Audience')).toHaveAttribute('readonly')
  fireEvent.click(screen.getByText('Continue'))
  fireEvent.click(await screen.findByText('Catalog'))
  fireEvent.click(screen.getByRole('switch', { name: 'read products' }))
  fireEvent.click(screen.getByText('Add policy'))

  const code = await screen.findByText(/provider: polarCLI\(\)/)
  expect(code).toHaveTextContent('organizationId: "org-id"')
  expect(code).toHaveTextContent('environment: "sandbox"')
  expect(screen.getByText(/polar auth login --sandbox/)).toBeVisible()
  expect(code).not.toHaveTextContent('audience:')
  expect(create).toHaveBeenCalledWith({
    issuer: CONFIG.BASE_URL,
    audience: CONFIG.BASE_URL,
    subject: ME,
    scopes: ['products:read'],
  })
  fireEvent.click(screen.getByText('Python'))
  const python = screen.getByText(/provider=PolarCLI\(\)/)
  expect(python).toHaveTextContent('organization_id="org-id"')
  expect(python).toHaveTextContent('environment="sandbox"')
})

it('preserves the CLI subject when another user edits the policy', () => {
  const policy = {
    issuer: CONFIG.BASE_URL,
    subject: OTHER,
    audience: CONFIG.BASE_URL,
    scopes: ['products:read'],
  } as schemas['FederationPolicy']
  render(
    <FederationPolicyForm
      organization={organization}
      policy={policy}
      onDone={vi.fn()}
    />,
  )
  expect(screen.getByLabelText('Polar user')).toHaveTextContent(
    'other@acme.com',
  )
})

it('keeps the Vercel subject on the team from the issuer', async () => {
  render(<FederationPolicyForm organization={organization} onDone={vi.fn()} />)
  fireEvent.click(screen.getByText('Vercel'))
  fireEvent.change(screen.getByLabelText('Issuer URL'), {
    target: { value: 'https://oidc.vercel.com/acme' },
  })
  fireEvent.click(screen.getByText('Continue'))
  fireEvent.change(await screen.findByLabelText('Project'), {
    target: { value: 'storefront' },
  })
  fireEvent.click(screen.getByText('Change'))
  fireEvent.change(screen.getByLabelText('Issuer URL'), {
    target: { value: 'https://oidc.vercel.com/globex' },
  })
  fireEvent.click(screen.getByText('Continue'))
  await screen.findByLabelText('Project')
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByText('What can it access?')).toBeVisible()
  expect(
    screen.getByText('owner:globex:project:storefront:environment:production'),
  ).toBeVisible()
})

it('quotes a custom audience in both SDKs', () => {
  const policy = { organization_id: organization.id, audience: 'my"app' }
  render(
    <FederationPolicySnippet
      preset={getFederationPolicyPreset('https://accounts.google.com')}
      policy={policy}
    />,
    { wrapper: TooltipProvider },
  )
  expect(screen.getByText(/provider: gcp\(\)/)).toHaveTextContent(
    'audience: "my\\"app"',
  )
  fireEvent.click(screen.getByText('Python'))
  expect(screen.getByText(/provider=GCP\(\)/)).toHaveTextContent(
    'audience="my\\"app"',
  )
})
