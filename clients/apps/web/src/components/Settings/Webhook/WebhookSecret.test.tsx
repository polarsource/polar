import EndpointsPage from '@/app/(main)/dashboard/[organization]/(header)/settings/webhooks/endpoints/[id]/EndpointsPage'
import { renderWithProviders } from '@/test-utils/render'
import { API_URL, server } from '@/test-utils/server'
import { schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { PathParamsContext } from 'next/dist/shared/lib/hooks-client-context.shared-runtime'
import { NuqsTestingAdapter } from 'nuqs/adapters/testing'
import type { ReactNode } from 'react'
import { expect, it, onTestFinished, vi } from 'vitest'
import NewWebhookModal from './NewWebhookModal'

vi.mock('@/hooks/queries', () => import('@/hooks/queries/webhooks'))
vi.mock('@/components/Layout/DashboardLayout', () => ({
  DashboardBody: ({
    header,
    children,
  }: {
    header: ReactNode
    children: ReactNode
  }) => (
    <>
      {header}
      {children}
    </>
  ),
}))
vi.mock('./WebhookDeliveriesTable', () => ({ default: () => null }))
vi.mock('./WebhookFilter', () => ({ WebhookFilter: () => null }))
vi.mock('./WebhookContextView', () => ({ default: () => null }))
vi.mock('./WebhookForm', () => ({
  FieldName: () => null,
  FieldUrl: () => null,
  FieldFormat: () => null,
  FieldApiVersion: () => null,
  FieldEvents: () => null,
}))

const organization = {
  id: 'org',
  slug: 'example',
  created_at: '2026-11-01',
} as schemas['Organization']
const endpoints = `${API_URL}/v1/webhooks/endpoints`
const endpoint = {
  id: 'hook',
  url: 'https://example.com/hook',
  format: 'raw',
  enabled: true,
}

it.each(['settings', 'onboarding'])(
  'shows the secret before completing creation from %s',
  async (entry) => {
    server.use(
      http.post(endpoints, () =>
        HttpResponse.json(
          { ...endpoint, secret: 'whsec_created' },
          { status: 201 },
        ),
      ),
    )
    const writeText = vi.fn()
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    onTestFinished(() => {
      Reflect.deleteProperty(navigator, 'clipboard')
    })
    const onSuccess = vi.fn()
    const props = {
      organization,
      hide: vi.fn(),
      isShown: true,
      onSuccess: entry === 'onboarding' ? onSuccess : undefined,
    }
    const { router, queryClient, rerender } = renderWithProviders(
      <NewWebhookModal {...props} />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    expect(await screen.findByDisplayValue('whsec_created')).toBeVisible()
    expect(router.push).not.toHaveBeenCalled()
    expect(onSuccess).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Copy Secret' }))
    expect(writeText).toHaveBeenCalledWith('whsec_created')
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(props.hide).toHaveBeenCalledOnce()
    rerender(<NewWebhookModal {...props} isShown={false} />)
    await waitFor(() => expect(document.body.style.overflow).not.toBe('hidden'))
    await waitFor(() =>
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0),
    )
    if (entry === 'onboarding') {
      expect(onSuccess).toHaveBeenCalledOnce()
      expect(router.push).not.toHaveBeenCalled()
    } else {
      expect(router.push).toHaveBeenCalledWith(
        '/dashboard/example/settings/webhooks/endpoints/hook',
      )
    }
  },
)

it('only shows a newly rotated secret until the user dismisses it', async () => {
  server.use(
    http.get(`${endpoints}/hook`, () =>
      HttpResponse.json({ ...endpoint, secret: 'whsec_legacy' }),
    ),
    http.patch(`${endpoints}/hook/secret`, () =>
      HttpResponse.json({ ...endpoint, secret: 'whsec_rotated' }),
    ),
  )
  const { queryClient } = renderWithProviders(
    <PathParamsContext.Provider value={{ id: 'hook' }}>
      <NuqsTestingAdapter>
        <EndpointsPage organization={organization} />
      </NuqsTestingAdapter>
    </PathParamsContext.Provider>,
  )
  const reset = await screen.findByRole('button', { name: 'Reset Secret' })
  expect(
    screen.queryByRole('button', { name: 'Copy Secret' }),
  ).not.toBeInTheDocument()
  fireEvent.click(reset)
  fireEvent.click(
    within(screen.getByRole('dialog')).getByRole('button', {
      name: 'Reset Secret',
    }),
  )
  expect(await screen.findByDisplayValue('whsec_rotated')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  await waitFor(() => expect(document.body.style.overflow).not.toBe('hidden'))
  await waitFor(() =>
    expect(screen.queryByDisplayValue('whsec_rotated')).not.toBeInTheDocument(),
  )
  await waitFor(() =>
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0),
  )
  fireEvent.click(reset)
  expect(screen.queryByDisplayValue('whsec_rotated')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(document.body.style.overflow).not.toBe('hidden')
})
