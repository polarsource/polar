import { schemas } from '@polar-sh/client'
import { render, screen } from '@testing-library/react'
import { ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { MissingFiles } from './MissingFiles'

const items = vi.hoisted(() => ({ current: [] as unknown[] }))

vi.mock('@/hooks/dashboardOrganization', () => ({
  useDashboardOrganization: () => ({ slug: 'acme' }),
}))

vi.mock('@/hooks/queries/merchantMigrations', () => ({
  useMigrationBenefits: () => ({ data: { items: items.current } }),
}))

vi.mock('@polar-sh/orbit', () => ({
  Text: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Alert: ({
    title,
    description,
  }: {
    title: string
    description: ReactNode
  }) => (
    <div role="alert">
      <h3>{title}</h3>
      {description}
    </div>
  ),
}))

vi.mock('@polar-sh/orbit/Box', () => ({
  Box: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}))

const migration = {
  id: 'mig_1',
  source_platform: 'lemon_squeezy',
  step: 'completed',
  operation: null,
} as unknown as schemas['MerchantMigration']

function benefit(
  id: string,
  missing_files: string[],
  benefit_id: string | null,
): unknown {
  return { id, description: `Pack ${id}`, missing_files, benefit_id }
}

describe('MissingFiles', () => {
  it('renders nothing when every file was copied', () => {
    items.current = [benefit('1', [], 'ben_1')]

    const { container } = render(<MissingFiles migration={migration} />)

    expect(container).toBeEmptyDOMElement()
  })

  it('links each benefit to where its files are uploaded', () => {
    items.current = [
      benefit('1', ['a.zip', 'b.zip'], 'ben_1'),
      benefit('2', ['c.zip'], null),
    ]

    render(<MissingFiles migration={migration} />)

    expect(
      screen.getByRole('heading', { name: 'Upload 3 files by hand' }),
    ).toBeTruthy()
    expect(screen.getByText('a.zip, b.zip')).toBeTruthy()
    expect(
      screen.getByRole('link', { name: 'Upload files' }).getAttribute('href'),
    ).toBe('/dashboard/acme/products/benefits/ben_1')
    expect(
      screen.getByRole('link', { name: 'Create benefit' }).getAttribute('href'),
    ).toBe('/dashboard/acme/products/benefits?create_benefit=true')
  })
})
