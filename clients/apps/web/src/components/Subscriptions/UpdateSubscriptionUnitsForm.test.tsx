import { toast } from '../Toast/use-toast'
import { schemas } from '@polar-sh/client'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UpdateSubscriptionUnitsForm } from './UpdateSubscriptionUnitsForm'

const mutateAsync = vi.fn()

vi.mock('@/hooks/queries/subscriptions', () => ({
  useUpdateSubscription: () => ({ mutateAsync, isPending: false }),
}))

vi.mock('../Settings/ProrationBehavior', () => ({
  ProrationBehavior: () => <div>Proration select</div>,
}))

vi.mock('../Toast/use-toast', () => ({ toast: vi.fn() }))

const subscription = {
  id: 'subscription-1',
  status: 'active',
  units: 10,
  product: { name: 'Devices', organization_id: 'org-1' },
} as unknown as schemas['Subscription']

const unitPrice = {
  amount_type: 'unit_based',
  minimum_units: 5,
  maximum_units: 50,
  unit_label: { en: { '=1': 'device', other: 'devices' } },
  tiers: { type: 'volume', tiers: [{ bound: null, unit_amount: 500 }] },
} as unknown as schemas['ProductPriceUnitBased']

const organization = {
  subscription_settings: { proration_behavior: 'prorate' },
} as unknown as schemas['Organization']

const renderForm = (overrides: Partial<schemas['Subscription']> = {}) =>
  render(
    <UpdateSubscriptionUnitsForm
      subscription={{ ...subscription, ...overrides }}
      unitPrice={unitPrice}
      organization={organization}
    />,
  )

const submit = (units: string) => {
  fireEvent.change(screen.getByRole('spinbutton'), {
    target: { value: units },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Update devices' }))
}

describe('UpdateSubscriptionUnitsForm', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mutateAsync.mockResolvedValue({ data: {} })
  })

  it('submits the new count with the default proration behavior', async () => {
    renderForm()

    submit('25')

    await waitFor(() =>
      expect(mutateAsync).toHaveBeenCalledWith({
        units: 25,
        proration_behavior: 'prorate',
      }),
    )
  })

  it.each([
    ['4', 'Minimum is 5 devices'],
    ['51', 'Maximum is 50 devices'],
    ['12.5', 'Must be a whole number'],
    ['', 'Enter a quantity'],
  ])('rejects "%s"', async (units, message) => {
    renderForm()

    submit(units)

    expect(await screen.findByText(message)).toBeDefined()
    expect(mutateAsync).not.toHaveBeenCalled()
  })

  it('shows a validation error from the API on the field', async () => {
    mutateAsync.mockResolvedValue({
      error: {
        detail: [
          {
            type: 'value_error',
            loc: ['body', 'units'],
            msg: 'Maximum 20 units allowed.',
          },
        ],
      },
    })
    renderForm()

    submit('25')

    expect(await screen.findByText('Maximum 20 units allowed.')).toBeDefined()
    expect(toast).not.toHaveBeenCalled()
  })

  it('hides the proration behavior while trialing', () => {
    renderForm({ status: 'trialing' })

    expect(screen.queryByText('Proration select')).toBeNull()
  })
})
