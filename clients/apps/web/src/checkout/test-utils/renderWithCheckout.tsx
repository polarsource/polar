import type { schemas } from '@polar-sh/client'
import type { AcceptedLocale } from '@polar-sh/i18n'
import { render } from '@testing-library/react'
import { useEffect } from 'react'
import { useFormState } from 'react-hook-form'
import { onTestFinished, vi } from 'vitest'
import type { ProductCheckoutPublic } from '../guards'
import {
  CheckoutProvider,
  useCheckout,
  type CheckoutContextProps,
  type ErrorResponse,
} from '../providers/CheckoutProvider'
import { checkoutClient } from '../utils/client'
import { createCheckout } from './makeCheckout'

type APIResult<T, E> = { data: T } | { error: E }

export type UpdateHandler = (
  body: schemas['CheckoutUpdatePublic'],
) => Promise<
  APIResult<schemas['CheckoutPublic'], ErrorResponse<'checkouts:client_update'>>
>
export type ConfirmHandler = (
  body: schemas['CheckoutConfirmStripe'],
) => Promise<
  APIResult<
    schemas['CheckoutPublicConfirmed'],
    ErrorResponse<'checkouts:client_confirm'>
  >
>
export type CancelPaymentHandler = () => Promise<
  APIResult<
    schemas['CheckoutPublic'],
    ErrorResponse<'checkouts:client_cancel_payment'>
  >
>

type CapturedContext = CheckoutContextProps & {
  errors: CheckoutContextProps['form']['formState']['errors']
}

interface RenderWithCheckoutOptions {
  checkout?: Partial<ProductCheckoutPublic>
  update: UpdateHandler
  confirm?: ConfirmHandler
  cancelPayment?: CancelPaymentHandler
  locale?: AcceptedLocale
}

const response = new Response()

const asFetchResponse = (result: APIResult<unknown, unknown>) => ({
  ...result,
  response,
})

export const renderWithCheckout = ({
  checkout: checkoutOverrides,
  update,
  confirm = vi.fn(),
  cancelPayment = vi.fn(),
  locale = 'en',
}: RenderWithCheckoutOptions) => {
  const checkout = createCheckout({
    // oxlint-disable-next-line typescript/no-explicit-any
    payment_processor: 'dummy' as any,
    ...checkoutOverrides,
  })

  const patch = vi
    .spyOn(checkoutClient, 'PATCH')
    // oxlint-disable-next-line typescript/no-explicit-any
    .mockImplementation((async (_path: string, init: any) =>
      asFetchResponse(await update(init.body))) as never)
  const post = vi
    .spyOn(checkoutClient, 'POST')
    // oxlint-disable-next-line typescript/no-explicit-any
    .mockImplementation((async (path: string, init: any) =>
      asFetchResponse(
        path.endsWith('/cancel-payment')
          ? await cancelPayment()
          : await confirm(init.body),
      )) as never)
  onTestFinished(() => {
    patch.mockRestore()
    post.mockRestore()
  })

  const ctxRef: { current: CapturedContext | null } = { current: null }

  const Capture = () => {
    const ctx = useCheckout()
    const formState = useFormState({ control: ctx.form.control })
    useEffect(() => {
      ctxRef.current = { ...ctx, errors: formState.errors }
    })
    return null
  }

  render(
    <CheckoutProvider
      clientSecret={checkout.client_secret}
      initialCheckout={checkout}
      locale={locale}
    >
      <Capture />
    </CheckoutProvider>,
  )

  return () => ctxRef.current!
}
