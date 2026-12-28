import { renderWithProviders } from '@/test-utils/render'
import { API_URL, server } from '@/test-utils/server'
import { schemas } from '@polar-sh/client'
import { screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { DownloadablesSection } from './DownloadablesSection'

const benefit = (archived: Record<string, boolean>) =>
  ({
    id: 'benefit-1',
    properties: { files: ['file-1', 'file-2'], archived },
  }) as unknown as schemas['BenefitDownloadables']

const file = (id: string, name: string) => ({
  id,
  name,
  downloaders: 0,
  downloads: 0,
  size_readable: '1 KB',
  flagged_malicious_at: null,
})

const respondWith = (items: ReturnType<typeof file>[]) =>
  server.use(
    http.get(`${API_URL}/v1/benefits/benefit-1/files`, () =>
      HttpResponse.json({
        items,
        pagination: { total_count: items.length, max_page: 1 },
      }),
    ),
  )

describe('DownloadablesSection', () => {
  it('shows the empty state once every file is archived', async () => {
    respondWith([file('file-1', 'alpha.pdf'), file('file-2', 'beta.pdf')])
    const { rerender, queryClient } = renderWithProviders(
      <DownloadablesSection benefit={benefit({})} />,
    )
    expect(await screen.findByText('alpha.pdf')).toBeInTheDocument()
    expect(screen.getByText('2 active')).toBeInTheDocument()

    respondWith([])
    rerender(
      <DownloadablesSection
        benefit={benefit({ 'file-1': true, 'file-2': true })}
      />,
    )
    await queryClient.invalidateQueries({
      queryKey: ['benefits', 'files', 'benefit-1'],
    })

    expect(await screen.findByText('No files uploaded yet')).toBeInTheDocument()
    expect(screen.queryByText('alpha.pdf')).not.toBeInTheDocument()
    expect(screen.getByText('0 active, 2 archived')).toBeInTheDocument()
  })
})
