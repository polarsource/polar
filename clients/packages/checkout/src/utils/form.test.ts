import type { Control, FieldValues } from 'react-hook-form'
import { describe, expect, it, vi } from 'vitest'
import { setServerValidationErrors } from './form'

const formWith = (mounted: string[]) => ({
  control: { _names: { mount: new Set(mounted) } } as Control<FieldValues>,
  setError: vi.fn(),
})

describe('setServerValidationErrors', () => {
  it('sets an error on each displayed field', () => {
    const form = formWith(['customer_email', 'customer_name'])

    setServerValidationErrors(
      [
        { loc: ['body', 'customer_email'], type: 'value_error', msg: 'Bad' },
        { loc: ['body', 'customer_name'], type: 'missing', msg: 'Required' },
      ],
      form,
    )

    expect(form.setError).toHaveBeenCalledTimes(2)
    expect(form.setError).toHaveBeenCalledWith('customer_email', {
      type: 'value_error',
      message: 'Bad',
    })
    expect(form.setError).toHaveBeenCalledWith('customer_name', {
      type: 'missing',
      message: 'Required',
    })
  })

  it('joins nested paths with dots', () => {
    const form = formWith(['customer_billing_address.postal_code'])

    setServerValidationErrors(
      [
        {
          loc: ['body', 'customer_billing_address', 'postal_code'],
          type: 'value_error',
          msg: 'Invalid',
        },
      ],
      form,
    )

    expect(form.setError).toHaveBeenCalledWith(
      'customer_billing_address.postal_code',
      { type: 'value_error', message: 'Invalid' },
    )
  })

  it('keeps an error on a group whose fields are displayed', () => {
    const form = formWith(['customer_billing_address.country'])

    setServerValidationErrors(
      [
        {
          loc: ['body', 'customer_billing_address'],
          type: 'value_error',
          msg: 'Unsupported country',
        },
      ],
      form,
    )

    expect(form.setError).toHaveBeenCalledWith('customer_billing_address', {
      type: 'value_error',
      message: 'Unsupported country',
    })
  })

  it('strips a union discriminator from the path', () => {
    const form = formWith(['customer_email'])

    setServerValidationErrors(
      [
        {
          loc: ['body', 'stripe', 'customer_email'],
          type: 'value_error',
          msg: 'Bad',
        },
      ],
      form,
      { discriminators: ['stripe'] },
    )

    expect(form.setError).toHaveBeenCalledWith('customer_email', {
      type: 'value_error',
      message: 'Bad',
    })
  })

  it('maps an aliased path to the field that displays it', () => {
    const form = formWith(['discount_code'])

    setServerValidationErrors(
      [{ loc: ['body', 'discount_id'], type: 'value_error', msg: 'Expired' }],
      form,
      { aliases: { discount_id: 'discount_code' } },
    )

    expect(form.setError).toHaveBeenCalledWith('discount_code', {
      type: 'value_error',
      message: 'Expired',
    })
  })

  it('shows errors on paths no field displays as one root error', () => {
    const form = formWith(['customer_email'])

    setServerValidationErrors(
      [
        { loc: ['body', 'discount_id'], type: 'value_error', msg: 'Expired.' },
        { loc: ['body', 'seats'], type: 'value_error', msg: 'Too many.' },
        { loc: ['body'], type: 'value_error', msg: 'Invalid body.' },
      ],
      form,
      { aliases: { discount_id: 'discount_code' } },
    )

    expect(form.setError).toHaveBeenCalledExactlyOnceWith('root', {
      type: 'server',
      message: 'Expired. Too many. Invalid body.',
    })
  })

  it('does nothing for an empty list', () => {
    const form = formWith([])

    setServerValidationErrors([], form)

    expect(form.setError).not.toHaveBeenCalled()
  })
})
