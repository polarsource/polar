import { stubLocationAssign } from '@/test-utils/location'
import { renderWithProviders } from '@/test-utils/render'
import { API_URL, apiError, server } from '@/test-utils/server'
import { createClient, schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import DownloadablesBenefitGrant from './DownloadablesBenefitGrant'

const portal = vi.hoisted(() => ({ active: true }))
vi.mock('@/components/CustomerPortal/CustomerPortalProvider', () => ({
  useIsCustomerPortal: () => portal.active,
}))

const benefitGrant = {
  benefit: { id: 'benefit-1', properties: { active_files: ['file-1'] } },
} as unknown as schemas['CustomerBenefitGrantDownloadables']

const createDownloadable = (
  url: string,
  expiresAt: Date,
): schemas['DownloadableRead'] => ({
  id: 'downloadable-1',
  benefit_id: 'benefit-1',
  file: {
    id: 'file-1',
    organization_id: 'org-1',
    name: 'guide.pdf',
    path: 'downloadable/org-1/guide.pdf',
    mime_type: 'application/pdf',
    size: 1024,
    size_readable: '1 KB',
    storage_version: null,
    checksum_etag: null,
    checksum_sha256_base64: null,
    checksum_sha256_hex: null,
    last_modified_at: null,
    version: null,
    service: 'downloadable',
    is_uploaded: true,
    download: { url, headers: {}, expires_at: expiresAt.toISOString() },
  },
})

const listResponse = (downloadable: schemas['DownloadableRead']) =>
  HttpResponse.json({
    items: [downloadable],
    pagination: { total_count: 1, max_page: 1 },
  })

const inOneHour = () => new Date(Date.now() + 60 * 60 * 1000)
const oneHourAgo = () => new Date(Date.now() - 60 * 60 * 1000)

const renderGrant = () =>
  renderWithProviders(
    <DownloadablesBenefitGrant
      api={createClient(API_URL, 'polar_cst_test')}
      benefitGrant={benefitGrant}
    />,
  )

const expireThenRespond = (response: () => Response) => {
  let requests = 0
  server.use(
    http.get(`${API_URL}/v1/customer-portal/downloadables/`, () => {
      requests += 1
      return requests === 1
        ? listResponse(
            createDownloadable('https://files.test/expired', oneHourAgo()),
          )
        : response()
    }),
  )
  return () => requests
}

const downloadLink = async () =>
  (await screen.findByText('guide.pdf'))
    .closest('li')
    ?.querySelector('a[download]') as HTMLAnchorElement

describe('DownloadablesBenefitGrant', () => {
  beforeEach(() => {
    portal.active = true
  })

  it('follows a download link that is still valid', async () => {
    server.use(
      http.get(`${API_URL}/v1/customer-portal/downloadables/`, () =>
        listResponse(
          createDownloadable('https://files.test/valid', inOneHour()),
        ),
      ),
    )
    renderGrant()

    const link = await downloadLink()

    expect(link).toHaveAttribute('href', 'https://files.test/valid')
    expect(fireEvent.click(link)).toBe(true)
  })

  it('downloads with a fresh link when the previous one has expired', async () => {
    const assign = stubLocationAssign()
    expireThenRespond(() =>
      listResponse(createDownloadable('https://files.test/fresh', inOneHour())),
    )
    renderGrant()

    expect(fireEvent.click(await downloadLink())).toBe(false)

    await waitFor(() =>
      expect(assign).toHaveBeenCalledWith('https://files.test/fresh'),
    )
    expect(
      screen.queryByText('Your session has expired'),
    ).not.toBeInTheDocument()
  })

  it('asks the customer to sign in again when their session has expired', async () => {
    const assign = stubLocationAssign()
    expireThenRespond(() => apiError(401, 'Unauthorized'))
    const { router } = renderGrant()

    fireEvent.click(await downloadLink())

    expect(
      await screen.findByText('Your session has expired'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('Sign in again to download your files.'),
    ).toBeInTheDocument()
    expect(assign).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Sign in again' }))

    expect(router.refresh).toHaveBeenCalled()
  })

  it('does not offer a portal sign-in outside the customer portal', async () => {
    portal.active = false
    expireThenRespond(() => apiError(401, 'Unauthorized'))
    renderGrant()

    fireEvent.click(await downloadLink())

    expect(
      await screen.findByText('Your session has expired'),
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: 'Sign in again' }),
    ).not.toBeInTheDocument()
  })

  it('does not follow the expired link when refreshing it fails', async () => {
    const assign = stubLocationAssign()
    const requestCount = expireThenRespond(() => apiError(404, 'NotFound'))
    renderGrant()

    fireEvent.click(await downloadLink())

    await waitFor(() => expect(requestCount()).toBe(2))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(assign).not.toHaveBeenCalled()
    expect(
      screen.queryByText('Your session has expired'),
    ).not.toBeInTheDocument()
  })
})
