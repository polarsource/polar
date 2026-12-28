import type { schemas } from '@polar-sh/client'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import PaymentMethod from './PaymentMethod'

const cardPayment = (wallet?: string | null): schemas['Payment'] =>
  ({
    method: 'card',
    method_metadata: { brand: 'visa', last4: '4242', wallet },
  }) as schemas['Payment']

describe('PaymentMethod', () => {
  it('shows the card alone when no wallet was used', () => {
    const { container } = render(<PaymentMethod payment={cardPayment(null)} />)

    expect(container.textContent).toContain('4242')
    expect(screen.queryByRole('img')).toBeNull()
  })

  it.each([
    ['apple_pay', 'Apple Pay'],
    ['google_pay', 'Google Pay'],
    ['samsung_pay', 'Samsung Pay'],
    ['link', 'Link'],
  ])('shows the %s logo on the card', (wallet, label) => {
    const { container } = render(
      <PaymentMethod payment={cardPayment(wallet)} />,
    )

    expect(screen.getByRole('img', { name: label })).toBeTruthy()
    expect(container.textContent).toContain('4242')
  })

  it('names a wallet that has no logo', () => {
    const { container } = render(
      <PaymentMethod payment={cardPayment('masterpass')} />,
    )

    expect(screen.queryByRole('img')).toBeNull()
    expect(container.textContent).toContain('Masterpass')
  })

  it('shows a logo for a non-card payment method', () => {
    render(
      <PaymentMethod
        payment={{ method: 'ideal', method_metadata: {} } as schemas['Payment']}
      />,
    )

    expect(screen.getByRole('img', { name: 'iDEAL | Wero' })).toBeTruthy()
  })
})
