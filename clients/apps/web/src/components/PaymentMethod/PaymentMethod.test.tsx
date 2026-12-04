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
    render(<PaymentMethod payment={cardPayment(null)} />)

    expect(screen.getByText('•••• 4242')).toBeTruthy()
    expect(screen.queryByRole('img')).toBeNull()
  })

  it.each([
    ['apple_pay', 'Apple Pay'],
    ['google_pay', 'Google Pay'],
  ])('shows the %s logo next to the card', (wallet, label) => {
    render(<PaymentMethod payment={cardPayment(wallet)} />)

    expect(screen.getByRole('img', { name: label })).toBeTruthy()
    expect(screen.getByText('•••• 4242')).toBeTruthy()
  })

  it('names a wallet that has no logo', () => {
    render(<PaymentMethod payment={cardPayment('samsung_pay')} />)

    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByText('Samsung Pay')).toBeTruthy()
  })
})
