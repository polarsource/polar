import type { Client, schemas } from '@polar-sh/client'
import type { ThemingPresetProps } from '@polar-sh/ui/hooks/theming'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { useEffect } from 'react'
import type { UseFormReturn } from 'react-hook-form'
import { useForm } from 'react-hook-form'
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  onTestFinished,
  vi,
} from 'vitest'
import type { ProductCheckoutPublic } from '../guards'
import {
  CheckoutFormContext,
  CheckoutFormProvider,
  useCheckoutForm,
  type CheckoutFormContextProps,
} from '../providers/CheckoutFormProvider'
import {
  CheckoutContext,
  type CheckoutContextProps,
} from '../providers/CheckoutProvider'
import { createCheckout } from '../test-utils/makeCheckout'
import CheckoutForm from './CheckoutForm'

const { mockLoadStripe, ElementsCapture, captureOptions } = vi.hoisted(() => {
  const captureOptions = vi.fn()
  const mockLoadStripe = vi.fn<() => Promise<object | null>>(() =>
    Promise.resolve({}),
  )
  const ElementsCapture = ({
    children,
    options,
  }: {
    children: React.ReactNode
    options: unknown
  }) => {
    captureOptions(options)
    return <>{children}</>
  }
  return { mockLoadStripe, ElementsCapture, captureOptions }
})

const lastElementsOptions = () => {
  const calls = captureOptions.mock.calls
  return calls.length ? calls[calls.length - 1][0] : null
}

vi.mock('@stripe/stripe-js', () => ({
  loadStripe: mockLoadStripe,
}))

vi.mock('@stripe/react-stripe-js', () => ({
  Elements: ElementsCapture,
  ElementsConsumer: ({
    children,
  }: {
    children: (ctx: { stripe: unknown; elements: unknown }) => React.ReactNode
  }) => <>{children({ stripe: null, elements: null })}</>,
  PaymentElement: (props: { onReady: () => void; onLoadError: () => void }) => (
    <div data-testid="mock-payment-element">
      <button type="button" onClick={props.onReady}>
        mock ready
      </button>
      <button type="button" onClick={props.onLoadError}>
        mock load error
      </button>
    </div>
  ),
}))

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
    // oxlint-disable-next-line typescript/no-explicit-any
  } as any
  globalThis.matchMedia ??= ((media: string) => ({
    matches: false,
    media,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof matchMedia
})

afterEach(() => {
  captureOptions.mockClear()
  mockLoadStripe.mockClear()
  vi.useRealTimers()
})

function FormWrapper({
  checkout,
  defaultValues,
  onForm,
  ...props
}: Omit<Parameters<typeof CheckoutForm>[0], 'form'> & {
  defaultValues?: Partial<schemas['CheckoutUpdatePublic']>
  onForm?: (form: UseFormReturn<schemas['CheckoutUpdatePublic']>) => void
}) {
  const form = useForm<schemas['CheckoutUpdatePublic']>({
    defaultValues: { customer_email: '', ...defaultValues },
  })
  // oxlint-disable-next-line react/exhaustive-deps
  useEffect(() => onForm?.(form), [])
  return <CheckoutForm form={form} checkout={checkout} {...props} />
}

const defaultProps = {
  update: vi.fn(async () => createCheckout()),
  confirm: vi.fn(async () => ({
    ...createCheckout(),
    status: 'confirmed' as const,
    customer_session_token: '',
  })),
  loading: false,
  loadingLabel: undefined,
  themePreset: {} as ThemingPresetProps,
}

const recurringProduct = {
  id: 'prod_1',
  name: 'Test',
  recurring_interval: 'month' as const,
  recurring_interval_count: null,
  is_recurring: true,
  meter_interval: null,
  meter_interval_count: null,
  trial_interval: null,
  trial_interval_count: null,
  visibility: 'public' as const,
  prices: [],
  benefits: [],
  medias: [],
  catalog_id: null,
  description: null,
  is_archived: false,
  is_current: true,
  organization_id: 'org_1',
  created_at: new Date().toISOString(),
  modified_at: null,
}

describe('CheckoutForm', () => {
  describe('CTA button label', () => {
    it('shows "Start trial" when trial is active', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        active_trial_interval: 'month',
        active_trial_interval_count: 1,
        is_payment_form_required: true,
        product: {
          ...recurringProduct,
          trial_interval: 'month',
          trial_interval_count: 1,
        },
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByRole('button', { name: 'Start trial' }),
      ).toBeInTheDocument()
    })

    it('shows "Subscribe now" for recurring paid product', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: true,
        product: recurringProduct,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByRole('button', { name: 'Subscribe now' }),
      ).toBeInTheDocument()
    })

    it('shows "Pay now" for one-time paid product', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: true,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByRole('button', { name: 'Pay now' }),
      ).toBeInTheDocument()
    })

    it('shows "Get for free" when payment is not required', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: false,
        is_payment_required: false,
        is_free_product_price: true,
        amount: 0,
        total_amount: 0,
        net_amount: 0,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByRole('button', { name: 'Get for free' }),
      ).toBeInTheDocument()
    })
  })

  describe('footer mandate text', () => {
    it('shows trial mandate for trial checkout', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: true,
        active_trial_interval: 'month',
        active_trial_interval_count: 1,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByText(/at the end of your trial period/),
      ).toBeInTheDocument()
    })

    it('shows subscription mandate for recurring product', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: true,
        product: recurringProduct,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByText(/on each subsequent billing date until you cancel/),
      ).toBeInTheDocument()
    })

    it('shows one-time mandate for one-time product', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: true,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(screen.getByText(/one-time charge/)).toBeInTheDocument()
    })

    it('shows merchant of record text for free product', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        is_payment_form_required: false,
        is_payment_required: false,
        is_free_product_price: true,
        amount: 0,
        total_amount: 0,
        net_amount: 0,
      })

      render(<FormWrapper checkout={checkout} {...defaultProps} locale="en" />)

      expect(
        screen.getByText(/online reseller & Merchant of Record/),
      ).toBeInTheDocument()
    })
  })

  describe('disabled state', () => {
    it('disables the submit button when disabled prop is true', () => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          disabled={true}
          locale="en"
        />,
      )

      expect(screen.getByRole('button')).toBeDisabled()
    })
  })

  describe('WebMCP tools', () => {
    const renderWithModelContext = (
      webMCP?: boolean,
      {
        checkout: overrides,
        defaultValues,
      }: {
        checkout?: Parameters<typeof createCheckout>[0]
        defaultValues?: Partial<schemas['CheckoutUpdatePublic']>
      } = {},
    ) => {
      const registerTool = vi.fn()
      Object.defineProperty(document, 'modelContext', {
        value: { registerTool },
        configurable: true,
      })
      onTestFinished(() => {
        delete (document as Document & { modelContext?: unknown }).modelContext
      })
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
        ...overrides,
      })
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          disabled={false}
          locale="en"
          webMCP={webMCP}
          defaultValues={defaultValues}
          onForm={(f) => {
            form = f
          }}
        />,
      )

      const execute = async (name: string, input = {}) => {
        const [tool] = registerTool.mock.calls.find(
          ([tool]) => tool.name === name,
        )!
        let result = ''
        await act(async () => {
          result = await tool.execute(input)
        })
        return result
      }

      return { registerTool, form, execute }
    }

    it('does not register tools by default', () => {
      const { registerTool } = renderWithModelContext()

      expect(registerTool).not.toHaveBeenCalled()
    })

    it('registers tools when webMCP is set', () => {
      const { registerTool } = renderWithModelContext(true)

      expect(registerTool).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'submit_checkout' }),
        expect.anything(),
      )
    })

    it('reports the missing required fields', async () => {
      const { execute } = renderWithModelContext(true)

      const state = JSON.parse(await execute('get_checkout_state'))

      expect(state.missing_required_fields).toEqual([
        'email',
        'name',
        'billing_address.country',
        'card_details',
      ])
    })

    it('fills in the customer details and normalizes the state', async () => {
      const { form, execute } = renderWithModelContext(true)

      await execute('set_customer_details', {
        email: 'buyer@example.com',
        billing_address: { country: 'us', state: 'California' },
      })

      expect(form.getValues('customer_email')).toBe('buyer@example.com')
      expect(form.getValues('customer_billing_address.country')).toBe('US')
      expect(form.getValues('customer_billing_address.state')).toBe('US-CA')
    })

    it('drops the state when the country changes', async () => {
      const { form, execute } = renderWithModelContext(true)

      await execute('set_customer_details', {
        billing_address: { country: 'US', state: 'CA' },
      })
      await execute('set_customer_details', {
        billing_address: { country: 'DE' },
      })

      expect(form.getValues('customer_billing_address.country')).toBe('DE')
      expect(form.getValues('customer_billing_address.state')).toBe('')
    })

    it('clears the tax ID when the country changes', async () => {
      const { form, execute } = renderWithModelContext(true, {
        checkout: {
          is_business_customer: true,
          customer_tax_id: 'DE123456789',
        },
        defaultValues: {
          customer_billing_address: { country: 'DE' },
          customer_tax_id: 'DE123456789',
        } as Partial<schemas['CheckoutUpdatePublic']>,
      })

      await execute('set_customer_details', {
        billing_address: { country: 'FR' },
      })

      expect(form.getValues('customer_tax_id')).toBe('')
    })

    it('rejects a product that is not on offer', async () => {
      const { execute } = renderWithModelContext(true)

      expect(await execute('update_order', { product: 'Yearly' })).toMatch(
        /^No product "Yearly" in this checkout/,
      )
    })
  })

  describe('trial unavailable notice', () => {
    const renderWithTrialUnavailable = (trialUnavailable: boolean) => {
      const checkout = createCheckout({
        // oxlint-disable-next-line typescript/no-explicit-any
        payment_processor: 'dummy' as any,
      })

      render(
        <CheckoutFormContext.Provider
          value={{ trialUnavailable } as CheckoutFormContextProps}
        >
          <FormWrapper checkout={checkout} {...defaultProps} locale="en" />
        </CheckoutFormContext.Provider>,
      )
    }

    it('shows the banner when trialUnavailable is true', () => {
      renderWithTrialUnavailable(true)

      expect(
        screen.getByText('No free trial for this purchase'),
      ).toBeInTheDocument()
      expect(screen.getByText(/you'll be charged today/i)).toBeInTheDocument()
    })

    it('does not show the banner when trialUnavailable is false', () => {
      renderWithTrialUnavailable(false)

      expect(
        screen.queryByText('No free trial for this purchase'),
      ).not.toBeInTheDocument()
    })
  })

  it('resets state field when country changes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let form: UseFormReturn<schemas['CheckoutUpdatePublic']> | null = null
    const update = vi.fn(async () => createCheckout())
    const checkout = createCheckout({
      // oxlint-disable-next-line typescript/no-explicit-any
      payment_processor: 'dummy' as any,
      billing_address_fields: {
        country: 'required',
        state: 'required',
        city: 'optional',
        postal_code: 'optional',
        line1: 'optional',
        line2: 'disabled',
      },
    })

    render(
      <FormWrapper
        checkout={checkout}
        {...defaultProps}
        update={update}
        onForm={(f) => {
          form = f
        }}
        defaultValues={{
          customer_billing_address: {
            country: 'SE',
            state: 'Stockholm',
            postal_code: '12391',
            city: 'Stockholm',
            line1: 'Foo St',
          },
        }}
        locale="en"
      />,
    )

    expect(form!.getValues('customer_billing_address.state')).toBe('Stockholm')
    expect(form!.getValues('customer_billing_address.postal_code')).toBe(
      '12391',
    )
    expect(form!.getValues('customer_billing_address.city')).toBe('Stockholm')
    expect(form!.getValues('customer_billing_address.line1')).toBe('Foo St')

    await act(async () => {
      form!.setValue('customer_billing_address.country', 'US')
    })

    await act(async () => {
      await vi.advanceTimersByTimeAsync(600)
    })

    // Only state should be reset
    expect(form!.getValues('customer_billing_address.state')).toBe('')
    expect(form!.getValues('customer_billing_address.postal_code')).toBe(
      '12391',
    )
    expect(form!.getValues('customer_billing_address.city')).toBe('Stockholm')
    expect(form!.getValues('customer_billing_address.line1')).toBe('Foo St')
  })

  it('displays validation error on billing address state field', async () => {
    let form: UseFormReturn<schemas['CheckoutUpdatePublic']> | null = null
    const checkout = createCheckout({
      // oxlint-disable-next-line typescript/no-explicit-any
      payment_processor: 'dummy' as any,
      billing_address_fields: {
        country: 'required',
        state: 'required',
        city: 'optional',
        postal_code: 'optional',
        line1: 'optional',
        line2: 'disabled',
      },
    })

    render(
      <FormWrapper
        checkout={checkout}
        {...defaultProps}
        onForm={(f) => {
          form = f
        }}
        defaultValues={{
          customer_billing_address: {
            country: 'US',
            state: 'California',
          },
        }}
        locale="en"
      />,
    )

    await act(async () => {
      form!.setError('customer_billing_address.state', {
        type: 'value_error',
        message: 'Invalid US state',
      })
    })

    expect(screen.getByText('Invalid US state')).toBeInTheDocument()
  })

  it('picks the state from a native select on touch devices, which in-app browsers cannot close mid-scroll', async () => {
    const matchMedia = vi.spyOn(window, 'matchMedia').mockImplementation(
      (media) =>
        ({
          matches: media === '(pointer: coarse)',
          media,
          addEventListener() {},
          removeEventListener() {},
        }) as unknown as MediaQueryList,
    )
    onTestFinished(() => matchMedia.mockRestore())
    let form: UseFormReturn<schemas['CheckoutUpdatePublic']> | null = null
    const checkout = createCheckout({
      // oxlint-disable-next-line typescript/no-explicit-any
      payment_processor: 'dummy' as any,
      billing_address_fields: {
        country: 'required',
        state: 'required',
        city: 'optional',
        postal_code: 'optional',
        line1: 'optional',
        line2: 'disabled',
      },
    })

    render(
      <FormWrapper
        checkout={checkout}
        {...defaultProps}
        onForm={(f) => {
          form = f
        }}
        defaultValues={{ customer_billing_address: { country: 'US' } }}
        locale="en"
      />,
    )

    const state = screen.getByTestId('billing-state')
    expect(state.tagName).toBe('SELECT')

    await act(async () => {
      fireEvent.change(state, { target: { value: 'US-VA' } })
    })

    expect(form!.getValues('customer_billing_address.state')).toBe('US-VA')
    expect(state).toHaveDisplayValue('Virginia')
  })

  it('clears billing address errors when country changes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let form: UseFormReturn<schemas['CheckoutUpdatePublic']> | null = null
    const checkout = createCheckout({
      // oxlint-disable-next-line typescript/no-explicit-any
      payment_processor: 'dummy' as any,
      billing_address_fields: {
        country: 'required',
        state: 'required',
        city: 'optional',
        postal_code: 'optional',
        line1: 'optional',
        line2: 'disabled',
      },
    })

    render(
      <FormWrapper
        checkout={checkout}
        {...defaultProps}
        onForm={(f) => {
          form = f
        }}
        defaultValues={{
          customer_billing_address: {
            country: 'US',
            state: 'California',
          },
        }}
        locale="en"
      />,
    )

    await act(async () => {
      form!.setError('customer_billing_address.state', {
        type: 'value_error',
        message: 'Invalid US state',
      })
    })

    expect(screen.getByText('Invalid US state')).toBeInTheDocument()

    await act(async () => {
      form!.setValue('customer_billing_address.country', 'CA')
    })

    await act(async () => {
      await vi.advanceTimersByTimeAsync(600)
    })

    expect(screen.queryByText('Invalid US state')).not.toBeInTheDocument()
  })

  describe('tax ID handling on country change', () => {
    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
    })

    const businessCheckout = (
      overrides: Partial<ProductCheckoutPublic> = {},
    ): ProductCheckoutPublic =>
      createCheckout({
        is_business_customer: true,
        customer_billing_address: { country: 'FR' },
        customer_tax_id: 'FR61954506077',
        billing_address_fields: {
          country: 'required',
          state: 'required',
          city: 'optional',
          postal_code: 'optional',
          line1: 'optional',
          line2: 'disabled',
        },
        ...overrides,
      })

    const renderForm = (
      checkout: ProductCheckoutPublic,
      update: () => Promise<schemas['CheckoutPublic']> = vi.fn(async () =>
        createCheckout(),
      ),
      defaultValues?: Partial<schemas['CheckoutUpdatePublic']>,
    ) => {
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          defaultValues={defaultValues}
          locale="en"
        />,
      )
      return { form, update }
    }

    const waitForDebounce = () =>
      act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })

    it('clears an applied tax ID on the server and form when the country changes', async () => {
      const update = vi.fn(async () => createCheckout())
      const { form } = renderForm(businessCheckout(), update, {
        customer_billing_address: {
          country: 'FR',
          state: '',
        },
        customer_tax_id: 'FR61954506077',
      })

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
      })
      await waitForDebounce()

      expect(update).toHaveBeenLastCalledWith({
        customer_billing_address: { country: 'US' },
        customer_tax_id: null,
      })
      expect(form.getValues('customer_tax_id')).toBe('')
    })

    it('clears a typed-but-unapplied tax ID when the country changes', async () => {
      const update = vi.fn(async () => createCheckout())
      const { form } = renderForm(
        businessCheckout({ customer_tax_id: null }),
        update,
        {
          customer_billing_address: {
            country: 'FR',
            state: '',
          },
          customer_tax_id: 'FR61954506077',
        },
      )

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
      })
      await waitForDebounce()

      expect(update).toHaveBeenLastCalledWith({
        customer_billing_address: { country: 'US' },
        customer_tax_id: null,
      })
      expect(form.getValues('customer_tax_id')).toBe('')
    })

    it('clears a stale customer_tax_id error when the country changes', async () => {
      const { form } = renderForm(businessCheckout(), undefined, {
        customer_billing_address: {
          country: 'FR',
          state: '',
        },
        customer_tax_id: 'FR61954506077',
      })

      await act(async () => {
        form.setError('customer_tax_id', {
          type: 'value_error',
          message: 'Invalid tax ID.',
        })
      })
      expect(screen.getByText('Invalid tax ID.')).toBeInTheDocument()

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
      })
      await waitForDebounce()

      expect(screen.queryByText('Invalid tax ID.')).not.toBeInTheDocument()
    })

    it('does not send customer_tax_id when the country changes and no tax id is present', async () => {
      const update = vi.fn(async () => createCheckout())
      const { form } = renderForm(
        createCheckout({
          billing_address_fields: {
            country: 'required',
            state: 'required',
            city: 'optional',
            postal_code: 'optional',
            line1: 'optional',
            line2: 'disabled',
          },
        }),
        update,
        {
          customer_billing_address: {
            country: 'FR',
            state: '',
          },
        },
      )

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
      })
      await waitForDebounce()

      expect(update).toHaveBeenLastCalledWith({
        customer_billing_address: { country: 'US' },
      })
    })

    it('resets both the state field and the tax ID when the country changes', async () => {
      const update = vi.fn(async () => createCheckout())
      const { form } = renderForm(businessCheckout(), update, {
        customer_billing_address: {
          country: 'SE',
          state: 'Stockholm',
          postal_code: '12391',
          city: 'Stockholm',
          line1: 'Foo St',
        },
        customer_tax_id: 'FR61954506077',
      })

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
      })
      await waitForDebounce()

      expect(form.getValues('customer_billing_address.state')).toBe('')
      expect(form.getValues('customer_tax_id')).toBe('')
      expect(update).toHaveBeenLastCalledWith({
        customer_billing_address: { country: 'US' },
        customer_tax_id: null,
      })
    })
  })

  describe('billing address saves', () => {
    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
    })

    it('waits for a complete address before saving it', async () => {
      const update = vi.fn(async () => createCheckout())
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'US' },
            billing_address_fields: {
              country: 'required',
              state: 'required',
              city: 'required',
              postal_code: 'required',
              line1: 'required',
              line2: 'disabled',
            },
          })}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          defaultValues={{
            customer_billing_address: {
              country: 'US',
              line1: '548 Market St',
              city: 'San Francisco',
              state: 'US-CA',
              postal_code: '',
            },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )
      const typePostalCode = async (postalCode: string) => {
        await act(async () => {
          form.setValue('customer_billing_address.postal_code', postalCode)
        })
        await act(async () => {
          await vi.advanceTimersByTimeAsync(600)
        })
      }

      for (const partial of ['9', '94', '941', '9410']) {
        await typePostalCode(partial)
      }
      expect(update).not.toHaveBeenCalled()

      await typePostalCode('94104')
      expect(update).toHaveBeenCalledExactlyOnceWith({
        customer_billing_address: expect.objectContaining({
          country: 'US',
          postal_code: '94104',
        }),
      })
    })

    it('saves a Canadian address once the province is chosen', async () => {
      const update = vi.fn(async () => createCheckout())
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'CA' },
            billing_address_fields: {
              country: 'required',
              state: 'required',
              city: 'disabled',
              postal_code: 'disabled',
              line1: 'disabled',
              line2: 'disabled',
            },
          })}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          defaultValues={{
            customer_billing_address: { country: 'CA', state: '' },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        form.setValue('customer_billing_address.state', 'CA-ON')
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })

      expect(update).toHaveBeenCalledExactlyOnceWith({
        customer_billing_address: expect.objectContaining({
          country: 'CA',
          state: 'CA-ON',
        }),
      })
    })

    const usAddressFields = {
      country: 'required',
      state: 'required',
      city: 'required',
      postal_code: 'required',
      line1: 'required',
      line2: 'disabled',
    } as const

    it('saves a country switched back before the previous country save returns', async () => {
      const update = vi.fn(
        () => new Promise<schemas['CheckoutPublic']>(() => {}),
      )
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'US' },
            billing_address_fields: usAddressFields,
          })}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          defaultValues={{
            customer_billing_address: {
              country: 'US',
              line1: '548 Market St',
              city: 'San Francisco',
              state: '',
              postal_code: '',
            },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        form.setValue('customer_billing_address.country', 'GB')
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })
      expect(update).toHaveBeenCalledWith({
        customer_billing_address: { country: 'GB' },
      })

      await act(async () => {
        form.setValue('customer_billing_address.country', 'US')
        form.setValue('customer_billing_address.postal_code', '9')
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })
      expect(update).toHaveBeenLastCalledWith({
        customer_billing_address: expect.objectContaining({
          country: 'US',
          postal_code: '9',
        }),
      })
    })

    it('saves a completed address even when another field changes right after', async () => {
      const update = vi.fn(async () => createCheckout())
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'US' },
            billing_address_fields: usAddressFields,
          })}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          defaultValues={{
            customer_billing_address: {
              country: 'US',
              line1: '548 Market St',
              city: 'San Francisco',
              state: 'US-CA',
              postal_code: '',
            },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        form.setValue('customer_billing_address.postal_code', '94104')
        form.setValue('customer_email', 'buyer@example.com')
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })

      expect(update).toHaveBeenCalledWith({
        customer_billing_address: expect.objectContaining({
          postal_code: '94104',
        }),
      })
    })

    it('saves a new country even when it arrives together with other address fields', async () => {
      const update = vi.fn(async () => createCheckout())
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'US' },
            billing_address_fields: {
              country: 'required',
              state: 'required',
              city: 'required',
              postal_code: 'required',
              line1: 'required',
              line2: 'disabled',
            },
          })}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          defaultValues={{
            customer_billing_address: { country: 'US', state: '' },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        form.setValue('customer_billing_address.country', 'GB')
        form.setValue('customer_billing_address.line1', '10 Downing St')
        form.setValue('customer_billing_address.city', 'London')
        form.setValue('customer_billing_address.postal_code', 'SW1A 2AA')
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })

      expect(update).toHaveBeenCalledExactlyOnceWith({
        customer_billing_address: expect.objectContaining({
          country: 'GB',
          postal_code: 'SW1A 2AA',
        }),
      })
    })

    it('still submits an address it did not save early', async () => {
      const update = vi.fn(async () => createCheckout())
      const confirm = vi.fn(defaultProps.confirm)
      render(
        <FormWrapper
          checkout={createCheckout({
            customer_billing_address: { country: 'US' },
            billing_address_fields: {
              country: 'required',
              state: 'required',
              city: 'required',
              postal_code: 'required',
              line1: 'required',
              line2: 'disabled',
            },
          })}
          {...defaultProps}
          update={update}
          confirm={confirm}
          defaultValues={{
            customer_email: 'buyer@example.com',
            customer_name: 'Buyer Example',
            customer_billing_address: {
              country: 'US',
              line1: '548 Market St',
              city: 'San Francisco',
              state: 'US-CA',
              postal_code: 'ABCDE',
            },
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )
      fireEvent.click(screen.getByText('mock ready'))

      await act(async () => {
        fireEvent.click(screen.getByRole('button', { name: 'Pay now' }))
      })

      expect(update).not.toHaveBeenCalled()
      expect(confirm).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({
          customer_billing_address: expect.objectContaining({
            postal_code: 'ABCDE',
          }),
        }),
        null,
        null,
      )
    })
  })

  describe('Stripe checkout form', () => {
    const stripeCheckout = (
      overrides: Partial<ProductCheckoutPublic> = {},
    ): ProductCheckoutPublic =>
      createCheckout({
        payment_processor: 'stripe',
        payment_processor_metadata: { publishable_key: 'pk_test_123' },
        ...overrides,
      })

    it('routes to StripeCheckoutForm when payment_processor is "stripe"', () => {
      render(
        <FormWrapper
          checkout={stripeCheckout()}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(mockLoadStripe).toHaveBeenCalledWith('pk_test_123', {
        developerTools: { assistant: { enabled: false } },
      })
      expect(screen.getByTestId('mock-payment-element')).toBeInTheDocument()
    })

    const renderStripeForm = () => {
      render(
        <FormWrapper
          checkout={stripeCheckout()}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )
      return screen.getByRole('button', { name: 'Pay now' })
    }

    it('enables submit once the Payment Element is ready', () => {
      const submit = renderStripeForm()
      expect(submit).toBeDisabled()
      fireEvent.click(screen.getByText('mock ready'))
      expect(submit).toBeEnabled()
    })

    it('disables submit again when the Payment Element is remounted', () => {
      const props = {
        ...defaultProps,
        themePreset: { stripe: {} } as ThemingPresetProps,
        locale: 'en' as const,
      }
      const { rerender } = render(
        <FormWrapper checkout={stripeCheckout()} {...props} />,
      )
      fireEvent.click(screen.getByText('mock ready'))

      rerender(
        <FormWrapper
          checkout={stripeCheckout({
            is_payment_form_required: false,
            is_payment_required: false,
            is_free_product_price: true,
            amount: 0,
            net_amount: 0,
            total_amount: 0,
          })}
          {...props}
        />,
      )
      rerender(<FormWrapper checkout={stripeCheckout()} {...props} />)

      expect(screen.getByRole('button', { name: 'Pay now' })).toBeDisabled()
    })

    it('shows an error when the Payment Element fails to load', async () => {
      const submit = renderStripeForm()
      await act(async () =>
        fireEvent.click(screen.getByText('mock load error')),
      )
      expect(submit).toBeDisabled()
      expect(
        screen.getByText(/payment form failed to load/),
      ).toBeInTheDocument()
    })

    it('shows an error when Stripe.js fails to load', async () => {
      mockLoadStripe.mockImplementationOnce(() =>
        Promise.reject(new Error('Failed to load Stripe.js')),
      )
      const submit = renderStripeForm()

      expect(
        await screen.findByText(/payment form failed to load/),
      ).toBeInTheDocument()
      expect(submit).toBeDisabled()
    })

    it('shows an error when loadStripe resolves to null', async () => {
      mockLoadStripe.mockImplementationOnce(() => Promise.resolve(null))
      const submit = renderStripeForm()

      expect(
        await screen.findByText(/payment form failed to load/),
      ).toBeInTheDocument()
      expect(submit).toBeDisabled()
    })

    it('hides the Stripe load error on a free checkout until payment is required', async () => {
      mockLoadStripe.mockImplementationOnce(() =>
        Promise.reject(new Error('Failed to load Stripe.js')),
      )
      const props = {
        ...defaultProps,
        themePreset: { stripe: {} } as ThemingPresetProps,
        locale: 'en' as const,
      }
      const { rerender } = render(
        <FormWrapper
          checkout={stripeCheckout({
            is_payment_form_required: false,
            is_payment_required: false,
            is_free_product_price: true,
            amount: 0,
            net_amount: 0,
            total_amount: 0,
          })}
          {...props}
        />,
      )

      await act(async () => {})
      expect(screen.getByRole('button', { name: 'Get for free' })).toBeEnabled()
      expect(
        screen.queryByText(/payment form failed to load/),
      ).not.toBeInTheDocument()

      rerender(<FormWrapper checkout={stripeCheckout()} {...props} />)

      expect(
        await screen.findByText(/payment form failed to load/),
      ).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Pay now' })).toBeDisabled()
    })

    it('does not render the PaymentElement when is_payment_form_required is false', () => {
      const checkout = stripeCheckout({
        is_payment_form_required: false,
        is_payment_required: false,
        is_free_product_price: true,
        amount: 0,
        net_amount: 0,
        total_amount: 0,
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(
        screen.queryByTestId('mock-payment-element'),
      ).not.toBeInTheDocument()
    })

    it('uses subscription mode when payment setup + payment are required and total > 0', () => {
      const checkout = stripeCheckout({
        is_payment_setup_required: true,
        is_payment_required: true,
        total_amount: 1500,
        currency: 'usd',
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({
        mode: 'subscription',
        setupFutureUsage: 'off_session',
        amount: 1500,
        currency: 'usd',
      })
    })

    it('uses payment mode for one-off payments', () => {
      const checkout = stripeCheckout({
        is_payment_setup_required: false,
        is_payment_required: true,
        total_amount: 999,
        currency: 'eur',
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({
        mode: 'payment',
        amount: 999,
        currency: 'eur',
      })
    })

    it('uses setup mode during a free trial with no payment due now', () => {
      const checkout = stripeCheckout({
        is_payment_setup_required: true,
        is_payment_required: false,
        total_amount: 0,
        currency: 'usd',
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({
        mode: 'setup',
        setupFutureUsage: 'off_session',
        currency: 'usd',
      })
    })

    it('passes the checkout payment method types to Elements', () => {
      const checkout = stripeCheckout({
        is_payment_setup_required: false,
        is_payment_required: true,
        total_amount: 999,
        currency: 'eur',
        payment_method_types: ['card', 'bancontact'],
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({
        mode: 'payment',
        paymentMethodTypes: ['card', 'bancontact'],
      })
    })

    it('passes a converted Stripe locale through Elements options', () => {
      render(
        <FormWrapper
          checkout={stripeCheckout()}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="pt-PT"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({ locale: 'pt' })
    })

    it('forwards customer_session_client_secret from payment_processor_metadata', () => {
      const checkout = stripeCheckout({
        payment_processor_metadata: {
          publishable_key: 'pk_test_123',
          customer_session_client_secret: 'cs_secret_abc',
        },
      })

      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      expect(lastElementsOptions()).toMatchObject({
        customerSessionClientSecret: 'cs_secret_abc',
      })
    })
  })

  describe('contact capture', () => {
    it('accepts checkbox toggles while a contact update is pending', async () => {
      const update = vi.fn(async () => createCheckout())
      render(
        <FormWrapper
          checkout={createCheckout()}
          {...defaultProps}
          update={update}
          isUpdatePending
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        fireEvent.click(
          screen.getByRole('checkbox', { name: /purchasing as a business/i }),
        )
      })
      expect(update).toHaveBeenLastCalledWith({ is_business_customer: true })
      await act(async () => {
        fireEvent.click(
          screen.getByRole('checkbox', { name: /purchasing as a business/i }),
        )
      })
      expect(update).toHaveBeenLastCalledWith({ is_business_customer: false })
    })

    const rejectingUpdate = () =>
      vi.fn(async () => {
        throw new Error('rejected')
      })

    const renderForm = (
      checkout: ProductCheckoutPublic = createCheckout(),
      update: () => Promise<schemas['CheckoutPublic']> = vi.fn(async () =>
        createCheckout(),
      ),
    ) => {
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      render(
        <FormWrapper
          checkout={checkout}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )
      return { update, form }
    }

    const fill = (label: string, value: string) => {
      const input = screen.getByLabelText(label)
      fireEvent.change(input, { target: { value } })
      fireEvent.blur(input)
    }

    it('stores the email once the buyer leaves the field', () => {
      const { update } = renderForm()

      fill('Email', 'buyer@example.com')

      expect(update).toHaveBeenCalledWith({
        customer_email: 'buyer@example.com',
      })
    })

    it('stores the cardholder name once the buyer leaves the field', () => {
      const { update } = renderForm()

      fill('Cardholder name', 'Buyer Example')

      expect(update).toHaveBeenCalledWith({ customer_name: 'Buyer Example' })
    })

    it('submits the typed contact details on the first click, while the field is still focused', async () => {
      const checkout = createCheckout({
        customer_billing_address: {
          country: 'US',
          line1: null,
          line2: null,
          postal_code: null,
          city: null,
          state: null,
        },
      })
      const confirm = vi.fn(defaultProps.confirm)
      const ProviderForm = () => {
        const { form, update, isUpdatePending } = useCheckoutForm()
        return (
          <CheckoutForm
            form={form}
            checkout={checkout}
            update={update}
            confirm={confirm}
            loading={false}
            loadingLabel={undefined}
            isUpdatePending={isUpdatePending}
            themePreset={{ stripe: {} } as ThemingPresetProps}
            locale="en"
          />
        )
      }
      render(
        <CheckoutContext.Provider
          value={{
            checkout,
            refresh: vi.fn(),
            update: vi.fn<CheckoutContextProps['update']>(
              async () =>
                ({ ok: true, value: checkout }) as Awaited<
                  ReturnType<CheckoutContextProps['update']>
                >,
            ),
            confirm: vi.fn(),
            cancelPayment: vi.fn(),
            client: {} as Client,
          }}
        >
          <CheckoutFormProvider>
            <ProviderForm />
          </CheckoutFormProvider>
        </CheckoutContext.Provider>,
      )
      fireEvent.click(screen.getByText('mock ready'))
      fireEvent.change(screen.getByLabelText('Email'), {
        target: { value: 'buyer@example.com' },
      })
      const name = screen.getByLabelText('Cardholder name')
      fireEvent.change(name, { target: { value: 'Buyer Example' } })
      const submit = screen.getByRole('button', { name: 'Pay now' })

      fireEvent.mouseDown(submit)
      await act(async () => {
        fireEvent.blur(name)
      })
      await act(async () => {
        fireEvent.mouseUp(submit)
        fireEvent.click(submit)
      })

      expect(confirm).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({
          customer_email: 'buyer@example.com',
          customer_name: 'Buyer Example',
        }),
        null,
        null,
      )
    })

    it('waits for an address the browser reads as one', () => {
      const { update } = renderForm()

      fill('Email', 'buyer@')

      expect(update).not.toHaveBeenCalled()
    })

    it('skips a value the checkout already holds', () => {
      const { update } = renderForm(
        createCheckout({ customer_email: 'buyer@example.com' }),
      )

      fill('Email', 'buyer@example.com')

      expect(update).not.toHaveBeenCalled()
    })

    it('clears the error left by a rejected write', async () => {
      const { form } = renderForm(createCheckout(), rejectingUpdate())
      act(() => form.setError('customer_email', { message: 'Server said no' }))
      expect(screen.getByText('Server said no')).toBeInTheDocument()

      await act(async () => {
        fill('Email', 'buyer@example.com')
      })

      expect(screen.queryByText('Server said no')).not.toBeInTheDocument()
    })

    it('keeps the error the rejected write raised', async () => {
      const holder: {
        form?: UseFormReturn<schemas['CheckoutUpdatePublic']>
      } = {}
      const failingUpdate = vi.fn(async () => {
        holder.form?.setError('customer_email', {
          message:
            'buyer@example.com is not a valid email address: The domain name example.com does not accept email.',
        })
        throw new Error('rejected')
      })

      holder.form = renderForm(createCheckout(), failingUpdate).form

      await act(async () => {
        fill('Email', 'buyer@example.com')
      })

      expect(
        screen.getByText(/The domain name example.com does not accept email/),
      ).toBeInTheDocument()
    })

    it('stores the value again after a rejected write', async () => {
      const { update } = renderForm(createCheckout(), rejectingUpdate())

      await act(async () => {
        fill('Email', 'buyer@example.com')
      })
      await act(async () => {
        fireEvent.blur(screen.getByLabelText('Email'))
      })

      expect(update).toHaveBeenCalledTimes(2)
    })

    it('keeps server validation errors visible when update rejects', async () => {
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      const update = vi.fn(async () => {
        form.setError('customer_email', {
          type: 'validation_error',
          message: 'Email is not deliverable',
        })
        throw new Error('validation failed')
      })
      render(
        <FormWrapper
          checkout={createCheckout()}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      await act(async () => {
        fill('Email', 'undeliverable@example.com')
      })

      expect(update).toHaveBeenCalledWith({
        customer_email: 'undeliverable@example.com',
      })
      expect(screen.getByText('Email is not deliverable')).toBeInTheDocument()
    })

    it('clears a stale error and shows the new server error on retry', async () => {
      let form!: UseFormReturn<schemas['CheckoutUpdatePublic']>
      const update = vi.fn(async () => {
        form.setError('customer_email', {
          type: 'validation_error',
          message: 'This domain does not accept email',
        })
        throw new Error('validation failed')
      })
      render(
        <FormWrapper
          checkout={createCheckout()}
          {...defaultProps}
          update={update}
          onForm={(f) => {
            form = f
          }}
          themePreset={{ stripe: {} } as ThemingPresetProps}
          locale="en"
        />,
      )

      act(() =>
        form.setError('customer_email', { message: 'Previous server error' }),
      )
      expect(screen.getByText('Previous server error')).toBeInTheDocument()

      await act(async () => {
        fill('Email', 'undeliverable@example.com')
      })

      expect(
        screen.queryByText('Previous server error'),
      ).not.toBeInTheDocument()
      expect(
        screen.getByText('This domain does not accept email'),
      ).toBeInTheDocument()
    })
  })
})
