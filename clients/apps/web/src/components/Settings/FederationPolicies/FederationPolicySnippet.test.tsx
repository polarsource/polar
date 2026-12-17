import { TooltipProvider } from '@polar-sh/orbit'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { getFederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicySnippet } from './FederationPolicySnippet'

const local = 'http://127.0.0.1:8000'

vi.mock('@/utils/config', () => ({
  CONFIG: { BASE_URL: 'http://127.0.0.1:8000', IS_SANDBOX: false },
}))
vi.mock('@/components/SyntaxHighlighterShiki/SyntaxHighlighterClient', () => ({
  SyntaxHighlighterProvider: ({ children }: { children: React.ReactNode }) =>
    children,
  SyntaxHighlighterClient: ({ code }: { code: string }) => <pre>{code}</pre>,
}))

it('points the CLI preset at a local Polar stack', () => {
  const preset = getFederationPolicyPreset(local)
  expect(preset.value).toBe('cli')
  expect(preset.subjectDescription).toContain('polar auth identity --local')

  render(
    <FederationPolicySnippet
      preset={preset}
      policy={{ organization_id: 'org-id', audience: local }}
    />,
    { wrapper: TooltipProvider },
  )
  expect(screen.getByText(/polar auth login --local/)).toBeVisible()
  const code = screen.getByText(/provider: polarCLI\(\)/)
  expect(code).toHaveTextContent(`baseUrl: "${local}"`)
  expect(code).not.toHaveTextContent('environment:')
  expect(code).not.toHaveTextContent('audience:')

  fireEvent.click(screen.getByText('Python'))
  const python = screen.getByText(/provider=PolarCLI\(\)/)
  expect(python).toHaveTextContent(`Polar(identity, base_url="${local}")`)
})
