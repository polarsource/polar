import { Toaster } from '@/components/Toast/Toaster'
import { acme, renderInbox } from '@/test-utils/inbox'
import { API_URL, apiError, server } from '@/test-utils/server'
import { setViewport } from '@/test-utils/viewport'
import type { schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { expect, it } from 'vitest'
import { NotificationDevicesSettings } from './NotificationDevicesSettings'
import { NotificationPreferencesSettings } from './NotificationPreferencesSettings'

type TypePreferences = schemas['NotificationTypePreferences']

const PREFERENCES_URL = `${API_URL}/v1/users/me/organizations/${acme.id}/notification-preferences`
const RECIPIENTS_URL = `${API_URL}/v1/notifications/recipients`

const newOrders: TypePreferences = {
  type: 'MaintainerNewProductSaleNotification',
  category: 'sales',
  label: 'New orders',
  description: 'A customer buys a one-time product.',
  default_channels: ['email', 'inbox', 'push'],
  required_channels: [],
  channels: ['email', 'inbox', 'push'],
}
const renewals: TypePreferences = {
  type: 'MaintainerSubscriptionRenewalNotification',
  category: 'sales',
  label: 'Subscription renewals',
  description: 'A subscription renews.',
  default_channels: [],
  required_channels: [],
  channels: [],
}
const disputes: TypePreferences = {
  type: 'dispute_opened',
  category: 'disputes',
  label: 'Disputes opened',
  description: 'A customer disputes a payment.',
  default_channels: ['email', 'inbox'],
  required_channels: ['email', 'inbox'],
  channels: ['email', 'inbox'],
}

const phone = {
  id: 'device_1',
  platform: 'ios',
  created_at: '2026-12-02T10:00:00Z',
  expo_push_token: 'ExponentPushToken[fictionalTokena9F2]',
}

const serveSettings = ({
  devices = [phone],
  saveFails = false,
}: { devices?: (typeof phone)[]; saveFails?: boolean } = {}) => {
  const preferences = {
    types: [newOrders, disputes, renewals],
    exclude_free_products: false,
  }
  const saved: unknown[] = []
  server.use(
    http.get(PREFERENCES_URL, () => HttpResponse.json(preferences)),
    http.patch(PREFERENCES_URL, async ({ request }) => {
      saved.push(await request.json())
      return saveFails
        ? apiError(500, 'InternalServerError')
        : HttpResponse.json(preferences)
    }),
    http.get(RECIPIENTS_URL, () =>
      HttpResponse.json({ items: devices, pagination: {} }),
    ),
    http.delete(
      `${RECIPIENTS_URL}/:id`,
      () => new HttpResponse(null, { status: 204 }),
    ),
  )
  return saved
}

const renderSettings = () =>
  renderInbox(
    <>
      <NotificationPreferencesSettings organization={acme} />
      <NotificationDevicesSettings />
      <Toaster />
    </>,
  )

const box = (name: string) => screen.findByRole('checkbox', { name })

it('lists the notifications the API returns under their category', async () => {
  serveSettings()
  renderSettings()

  const headers = await screen.findAllByRole('rowheader')

  expect(headers.map((header) => header.textContent)).toEqual([
    'Sales',
    'New ordersA customer buys a one-time product.',
    'Subscription renewalsA subscription renews.',
    'Disputes',
    'Disputes openedA customer disputes a payment.',
  ])
  expect(
    screen
      .getAllByRole('columnheader')
      .map((header) => header.getAttribute('scope')),
  ).toEqual(['col', 'col', 'col', 'col'])
})

it.each(['Inbox', 'Email'])(
  'locks %s on a notification with a required email and says why',
  async (channel) => {
    const saved = serveSettings()
    renderSettings()

    const required = await box(`${channel} for Disputes opened, required`)
    fireEvent.click(required)
    fireEvent.focus(required)

    expect(await screen.findByRole('tooltip')).toHaveTextContent('Required')
    expect(required).toBeChecked()
    expect(required).toHaveAttribute('aria-disabled', 'true')
    expect(saved).toEqual([])
  },
)

it('turns a notification off when Inbox is unchecked', async () => {
  const saved = serveSettings()
  renderSettings()

  fireEvent.click(await box('Inbox for New orders'))

  await waitFor(() =>
    expect(saved).toEqual([{ types: { [newOrders.type]: [] } }]),
  )
  expect(await box('Email for New orders')).not.toBeChecked()
  expect(await box('Push for New orders')).not.toBeChecked()
})

it('checks Inbox with Email and saves only the changed notification', async () => {
  const saved = serveSettings()
  renderSettings()

  fireEvent.click(await box('Email for Subscription renewals'))
  fireEvent.click(await box('Push for New orders'))

  await waitFor(() =>
    expect(saved).toEqual([
      { types: { [renewals.type]: ['inbox', 'email'] } },
      { types: { [newOrders.type]: ['inbox', 'email'] } },
    ]),
  )
  expect(await box('Inbox for Subscription renewals')).toBeChecked()
})

it('puts the box back and tells the member when the save fails', async () => {
  serveSettings({ saveFails: true })
  renderSettings()

  fireEvent.click(await box('Email for New orders'))

  expect(
    await screen.findByText("Couldn't save your notification settings"),
  ).toBeInTheDocument()
  expect(await box('Email for New orders')).toBeChecked()
})

it('saves the free products switch', async () => {
  const saved = serveSettings()
  renderSettings()

  fireEvent.click(
    await screen.findByRole('switch', { name: 'Exclude free products' }),
  )

  await waitFor(() => expect(saved).toEqual([{ exclude_free_products: true }]))
})

it('turns the Push column off without a device', async () => {
  serveSettings({ devices: [] })
  renderSettings()

  expect(await box('Push for New orders')).toBeDisabled()
  expect(await box('Push for Disputes opened')).toBeDisabled()
  expect(await box('Email for New orders')).toBeEnabled()
  expect(
    screen.getByText(/Push is off until you register a device/),
  ).toBeInTheDocument()
})

it('keeps Push available and says so when the devices fail to load', async () => {
  serveSettings()
  server.use(http.get(RECIPIENTS_URL, () => apiError(404, 'ResourceNotFound')))
  renderSettings()

  expect(await box('Push for New orders')).toBeEnabled()
  expect(screen.getByText("Couldn't load your devices")).toBeInTheDocument()
  expect(
    screen.queryByText(/Push is off until you register a device/),
  ).not.toBeInTheDocument()
})

it('shows the end of a device token and turns Push off once it is removed', async () => {
  serveSettings()
  renderSettings()

  expect(
    await screen.findByText('Registered Dec 2, 2026 · token ending in a9F2'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/fictionalToken/)).not.toBeInTheDocument()
  expect(await box('Push for New orders')).toBeEnabled()

  fireEvent.click(
    screen.getByRole('button', {
      name: 'Remove iOS device. Registered Dec 2, 2026',
    }),
  )

  await waitFor(() =>
    expect(screen.queryByText(/a9F2/)).not.toBeInTheDocument(),
  )
  expect(await box('Push for New orders')).toBeDisabled()
})

it('stacks one card per notification on a narrow screen', async () => {
  setViewport({ width: 375 })
  serveSettings()
  renderSettings()

  expect(await box('Email for New orders')).toBeChecked()
  expect(screen.getByText('Email · Required')).toBeInTheDocument()
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
})
