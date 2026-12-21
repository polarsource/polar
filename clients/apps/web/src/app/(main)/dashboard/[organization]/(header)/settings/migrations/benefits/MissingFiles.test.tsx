import { schemas } from '@polar-sh/client'
import { fireEvent, render, screen } from '@testing-library/react'
import { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MissingFiles } from './MissingFiles'

const state = vi.hoisted(() => ({
  items: [] as unknown[],
  mutate: vi.fn(),
}))

vi.mock('@/hooks/dashboardOrganization', () => ({
  useDashboardOrganization: () => ({ slug: 'acme' }),
}))

vi.mock('@/hooks/queries/merchantMigrations', () => ({
  useMigrationBenefits: () => ({ data: { items: state.items } }),
  useAddMissingMigrationFile: () => ({
    mutate: state.mutate,
    isPending: false,
    error: null,
  }),
}))

vi.mock('@polar-sh/orbit', () => ({
  Text: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Button: ({
    children,
    onClick,
  }: {
    children: ReactNode
    onClick?: () => void
  }) => <button onClick={onClick}>{children}</button>,
  Alert: ({ title }: { title: string }) => <div role="alert">{title}</div>,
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
  return {
    id,
    description: `Pack ${id}`,
    missing_files,
    benefit_id,
    files: missing_files.map((name) => ({ name, size: 2048 })),
  }
}

describe('MissingFiles', () => {
  beforeEach(() => {
    state.mutate.mockReset()
  })

  it('renders nothing when every file was copied', () => {
    state.items = [benefit('1', [], 'ben_1')]

    const { container } = render(<MissingFiles migration={migration} />)

    expect(container).toBeEmptyDOMElement()
  })

  it('lists each missing file under its benefit', () => {
    state.items = [
      benefit('1', ['a.zip', 'b.zip'], 'ben_1'),
      benefit('2', ['c.zip'], null),
    ]

    render(<MissingFiles migration={migration} />)

    expect(screen.getByText('3 files left')).toBeTruthy()
    expect(screen.getByText('a.zip')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Upload' })).toHaveLength(3)
    expect(
      screen.getAllByText('Polar creates this benefit with your first upload'),
    ).toHaveLength(1)
  })

  it("uploads the picked file under the missing file's name", () => {
    state.items = [benefit('1', ['a.zip'], 'ben_1')]
    render(<MissingFiles migration={migration} />)

    fireEvent.change(screen.getByLabelText('Upload a.zip'), {
      target: { files: [new File(['x'], 'my-copy.zip')] },
    })

    expect(state.mutate).toHaveBeenCalledOnce()
    const [{ benefitId, file }] = state.mutate.mock.calls[0]
    expect(benefitId).toBe('1')
    expect(file.name).toBe('a.zip')
  })
})
