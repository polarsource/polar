import { renderWithProviders } from '@/test-utils/render'
import { API_URL, apiError, server } from '@/test-utils/server'
import type { schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AuthenticatePage from './authenticate/AuthenticatePage'
import RequestPage from './request/RequestPage'

const getToken = vi.hoisted(() => vi.fn())
const resetTurnstile = vi.hoisted(() => vi.fn())

vi.mock('@/hooks/useTurnstile', () => ({
  TURNSTILE_SCRIPT_URL: 'https://example.com/turnstile.js',
  useTurnstile: () => ({
    getToken,
    reset: resetTurnstile,
  }),
}))

const base = `${API_URL}/v1/customer-portal/customer-session`
const organization = {
  id: 'org',
  slug: 'acme',
  display_name: 'Acme',
} as schemas['CustomerOrganization']
const customers = [
  { id: 'first', name: 'First team' },
  { id: 'second', name: 'Second team' },
]
const returnTo = '/acme/portal/orders?status=paid'

const enterCode = () => {
  const { router } = renderWithProviders(
    <AuthenticatePage organization={organization} returnTo={returnTo} />,
  )
  expect(screen.queryByText('First team')).toBeNull()
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'ABC123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
  return router
}

describe('Portal email verification', () => {
  beforeEach(() => {
    resetTurnstile.mockReset()
    getToken
      .mockReset()
      .mockResolvedValue({ type: 'token', token: 'turnstile-token' })
    server.use(
      http.get(`${base}/introspect`, () => apiError(401, 'Unauthorized')),
    )
  })

  it('requests a code with just the email and Turnstile proof', async () => {
    let body: unknown
    server.use(
      http.post(`${base}/start`, () => new HttpResponse(null, { status: 201 })),
      http.post(`${base}/email-otp/request`, async ({ request }) => {
        body = await request.json()
        return new HttpResponse(null, { status: 202 })
      }),
    )
    const { router } = renderWithProviders(
      <RequestPage
        organization={organization}
        email="shared@example.com"
        returnTo={returnTo}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith(
        `${window.location.origin}/acme/portal/authenticate?return_to=${encodeURIComponent(returnTo)}`,
      ),
    )
    expect(body).toEqual({
      email: 'shared@example.com',
      'cf-turnstile-response': 'turnstile-token',
    })
  })

  it('locks the email while Turnstile holds up the submit', async () => {
    let settleToken: (result: { type: 'failed' }) => void = () => {}
    getToken.mockReturnValue(
      new Promise((resolve) => {
        settleToken = resolve
      }),
    )
    renderWithProviders(
      <RequestPage organization={organization} email="shared@example.com" />,
    )
    const input = screen.getByRole<HTMLInputElement>('textbox')
    expect(input.readOnly).toBe(false)

    fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
    await waitFor(() => expect(input.readOnly).toBe(true))

    settleToken({ type: 'failed' })
    await screen.findByText('Verification failed. Please try again.')
    expect(input.readOnly).toBe(false)
  })

  it('hands the form back when Turnstile needs the visitor', async () => {
    getToken.mockResolvedValueOnce({ type: 'interaction_required' })
    server.use(
      http.post(`${base}/start`, () => new HttpResponse(null, { status: 201 })),
      http.post(
        `${base}/email-otp/request`,
        () => new HttpResponse(null, { status: 202 }),
      ),
    )
    const { router } = renderWithProviders(
      <RequestPage organization={organization} email="shared@example.com" />,
    )
    const input = screen.getByRole<HTMLInputElement>('textbox')

    fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
    await waitFor(() => expect(getToken).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(input.readOnly).toBe(false))
    expect(
      screen.queryByText('Verification failed. Please try again.'),
    ).toBeNull()
    expect(resetTurnstile).not.toHaveBeenCalled()
    expect(router.push).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
    await waitFor(() => expect(router.push).toHaveBeenCalledTimes(1))
  })

  it('never renders account names from an unverified request', async () => {
    server.use(
      http.post(`${base}/start`, () => new HttpResponse(null, { status: 201 })),
      http.post(`${base}/email-otp/request`, () =>
        HttpResponse.json(
          { customers, detail: 'Please request a new code.' },
          { status: 409 },
        ),
      ),
    )
    renderWithProviders(
      <RequestPage organization={organization} email="shared@example.com" />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Access my purchases' }))
    await screen.findByText('Please request a new code.')
    expect(screen.queryByText('First team')).toBeNull()
  })

  it('redirects immediately for a single verified account', async () => {
    server.use(
      http.post(`${base}/email-otp/verify`, () =>
        HttpResponse.json({ token: 'single' }),
      ),
    )
    const router = enterCode()
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith(
        `${window.location.origin}${returnTo}&customer_session_token=single`,
      ),
    )
  })

  it('selects an account after verification without requesting another code', async () => {
    const requests: unknown[] = []
    server.use(
      http.post(`${base}/email-otp/verify`, async ({ request }) => {
        requests.push(await request.json())
        return HttpResponse.json({ customers })
      }),
      http.post(`${base}/select`, async ({ request }) => {
        requests.push(await request.json())
        return HttpResponse.json({ token: 'selected' })
      }),
    )
    const router = enterCode()
    await screen.findByText('First team')
    expect(router.push).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('radio', { name: 'Second team' }))
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith(
        `${window.location.origin}${returnTo}&customer_session_token=selected`,
      ),
    )
    expect(requests).toEqual([{ code: 'ABC123' }, { customer_id: 'second' }])
  })

  it('lets the customer start over when selection expires', async () => {
    server.use(
      http.post(`${base}/email-otp/verify`, () =>
        HttpResponse.json({ customers }),
      ),
      http.post(`${base}/select`, () =>
        apiError(401, 'InvalidAuthenticationSession'),
      ),
    )
    const router = enterCode()
    fireEvent.click(await screen.findByRole('radio', { name: 'First team' }))
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    await screen.findByText(/please request a new/i)
    expect(
      screen.getByRole('link', { name: /back/i }).getAttribute('href'),
    ).toContain('/acme/portal/request?return_to=')
    expect(router.push).not.toHaveBeenCalled()
  })
})
