import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { TooltipProvider } from '@polar-sh/orbit'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { FederationPolicyForm } from './FederationPolicyForm'
import { getFederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicySnippet } from './FederationPolicySnippet'

const organization = { id: 'org-id' } as schemas['Organization']
const { ME, OTHER, OUTSIDER } = vi.hoisted(() => ({
  ME: 'ad662d9e-06a5-4142-bc8a-13aa64603cb7',
  OTHER: '5b0c6f0e-3f0b-4d53-9a53-0f3f6f5a1c11',
  OUTSIDER: 'c1f7a7de-93c4-4d0e-8f43-6c1d7f0b2a22',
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

const renderPolicy = (subject: string) => {
  const policy = {
    issuer: CONFIG.BASE_URL,
    subject,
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
}

const renderNew = () =>
  render(<FederationPolicyForm organization={organization} onDone={vi.fn()} />)

it('returns to the workload when a policy already trusts it', async () => {
  create.mockResolvedValue({
    error: { error: 'FederationPolicyAlreadyExists', detail: '' },
  })
  renderNew()
  fireEvent.click(screen.getByText('Continue'))
  fireEvent.change(await screen.findByLabelText('Repository'), {
    target: { value: 'acme/app' },
  })
  fireEvent.change(screen.getByRole('textbox', { name: 'Environment' }), {
    target: { value: 'production' },
  })
  fireEvent.click(screen.getByText('Continue'))
  fireEvent.click(await screen.findByText('Select all'))
  fireEvent.click(screen.getByText('Add policy'))
  expect(await screen.findByText(/Another policy already trusts/)).toBeVisible()
})

it('marks each invalid workload input until it is edited', async () => {
  renderNew()
  fireEvent.click(screen.getByText('Continue'))
  const repository = await screen.findByLabelText('Repository')
  fireEvent.change(repository, {
    target: { value: 'acme/app:bad' },
  })
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByText('Enter the environment')).toBeVisible()
  expect(repository).toHaveAccessibleDescription(/not a URL/)
  fireEvent.change(repository, { target: { value: 'acme/app' } })
  await waitFor(() => expect(repository).toBeValid())
})

it('selects the team member a saved CLI policy trusts', () => {
  renderPolicy(OTHER)
  expect(screen.getByLabelText('Polar user')).toHaveTextContent(
    'other@acme.com',
  )
})

it('trusts a user ID entered by hand', async () => {
  Element.prototype.scrollIntoView = vi.fn()
  renderPolicy(ME)
  fireEvent.keyDown(screen.getByLabelText('Polar user'), { key: 'Enter' })
  fireEvent.keyDown(screen.getByRole('option', { name: 'Enter a user ID' }), {
    key: 'Enter',
  })
  fireEvent.change(screen.getByLabelText('User ID'), {
    target: { value: ` ${OUTSIDER.toUpperCase()} ` },
  })
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByText('What can it access?')).toBeVisible()
  expect(screen.getByText(`User ${OUTSIDER}`)).toBeVisible()
})

it('builds the Vercel subject and keeps its team in sync with the issuer', async () => {
  renderNew()
  fireEvent.click(screen.getByText('Vercel'))
  fireEvent.change(screen.getByLabelText('Issuer URL'), {
    target: { value: 'https://oidc.vercel.com/https://oidc.vercel.com/acme' },
  })
  fireEvent.click(screen.getByText('Continue'))
  const project = await screen.findByLabelText('Project')
  fireEvent.change(project, { target: { value: 'store:front' } })
  fireEvent.click(screen.getByText('Continue'))
  expect(
    await screen.findByText("The project can't contain a colon"),
  ).toBeVisible()
  fireEvent.change(project, { target: { value: 'storefront' } })
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByText('What can it access?')).toBeVisible()
  expect(
    screen.getByText('owner:acme:project:storefront:environment:production'),
  ).toBeVisible()

  fireEvent.click(screen.getAllByText('Change')[0])
  fireEvent.change(screen.getByLabelText('Issuer URL'), {
    target: { value: 'https://oidc.vercel.com/globex' },
  })
  fireEvent.click(screen.getByText('Continue'))
  expect(await screen.findByLabelText('Project')).toHaveValue('storefront')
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
