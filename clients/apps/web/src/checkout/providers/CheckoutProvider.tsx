'use client'

import {
  API_VERSION,
  ClientResponseError,
  createClient,
  unwrap,
  type Client,
  type operations,
  type schemas,
} from '@polar-sh/client'

import { createContext, useCallback, useContext, useState } from 'react'

import { getPublicServerURL } from '@/utils/api'

// Mimicking the SDK error handling pattern, for now.
// Extract non-200 status codes from a responses object
type ResponseMap = Record<number, { content?: Record<string, unknown> }>

type ErrorCodes<T extends ResponseMap> = Exclude<keyof T, 200 | 201 | 202 | 204>

// Filter error codes to only those with application/json content
type JsonErrorCodes<T extends ResponseMap> = {
  [K in ErrorCodes<T>]: T[K] extends {
    content: { 'application/json': unknown }
  }
    ? K
    : never
}[ErrorCodes<T>]

type ErrorTypes<T extends ResponseMap> = {
  [K in JsonErrorCodes<T>]: T[K] extends {
    content: { 'application/json': { error: infer E } }
  }
    ? E
    : never
}[JsonErrorCodes<T>]

type SuccessBody<T extends ResponseMap> = T[200] extends {
  content: { 'application/json': infer R }
}
  ? R
  : never

type APIError<T extends keyof operations> = {
  error: ErrorTypes<operations[T]['responses']>
  detail: string
}

type ValidationError = {
  error: 'PolarRequestValidationError' | 'RequestValidationError'
  detail: { input: unknown; loc: string[]; msg: string; type: string }[]
}

export type ErrorResponse<T extends keyof operations> =
  | APIError<T>
  | ValidationError

export type Result<T extends keyof operations> =
  | { ok: true; error: never; value: SuccessBody<operations[T]['responses']> }
  | {
      ok: false
      error: ErrorResponse<T> | null
      value: never
    }

const checkoutsClientConfirm = async (
  api: Client,
  path: operations['checkouts:client_confirm']['parameters']['path'],
  body: operations['checkouts:client_confirm']['requestBody']['content']['application/json'],
): Promise<Result<'checkouts:client_confirm'>> => {
  try {
    const confirmedCheckout = await unwrap(
      api.POST('/v1/checkouts/client/{client_secret}/confirm', {
        params: { path },
        body,
      }),
    )

    return {
      ok: true,
      value: confirmedCheckout,
    } as Result<'checkouts:client_confirm'>
  } catch (error) {
    if (error instanceof ClientResponseError) {
      return {
        ok: false,
        error: error.error as ErrorResponse<'checkouts:client_confirm'>,
      } as Result<'checkouts:client_confirm'>
    }

    return {
      ok: false,
      error: null,
    } as Result<'checkouts:client_confirm'>
  }
}

const checkoutsClientUpdate = async (
  api: Client,
  path: operations['checkouts:client_update']['parameters']['path'],
  body: operations['checkouts:client_update']['requestBody']['content']['application/json'],
): Promise<Result<'checkouts:client_update'>> => {
  try {
    const updatedCheckout = await unwrap(
      api.PATCH('/v1/checkouts/client/{client_secret}', {
        params: { path },
        body,
      }),
    )

    return {
      ok: true,
      value: updatedCheckout,
    } as Result<'checkouts:client_update'>
  } catch (error) {
    if (error instanceof ClientResponseError) {
      return {
        ok: false,
        error: error.error as ErrorResponse<'checkouts:client_update'>,
      } as Result<'checkouts:client_update'>
    }
    return { ok: false, error: null } as Result<'checkouts:client_update'>
  }
}

const checkoutsClientCancelPayment = async (
  api: Client,
  path: operations['checkouts:client_cancel_payment']['parameters']['path'],
): Promise<Result<'checkouts:client_cancel_payment'>> => {
  try {
    const checkout = await unwrap(
      api.POST('/v1/checkouts/client/{client_secret}/cancel-payment', {
        params: { path },
      }),
    )

    return {
      ok: true,
      value: checkout,
    } as Result<'checkouts:client_cancel_payment'>
  } catch (error) {
    if (error instanceof ClientResponseError) {
      return {
        ok: false,
        error: error.error as ErrorResponse<'checkouts:client_cancel_payment'>,
      } as Result<'checkouts:client_cancel_payment'>
    }
    return {
      ok: false,
      error: null,
    } as Result<'checkouts:client_cancel_payment'>
  }
}

const stub = (): never => {
  throw new Error('You forgot to wrap your component in <CheckoutProvider>.')
}

export interface CheckoutContextProps {
  checkout: schemas['CheckoutPublic']
  update: (
    data: schemas['CheckoutUpdatePublic'],
  ) => Promise<Result<'checkouts:client_update'>>
  confirm: (
    data: schemas['CheckoutConfirmStripe'],
  ) => Promise<Result<'checkouts:client_confirm'>>
  cancelPayment: () => Promise<Result<'checkouts:client_cancel_payment'>>
}

// @ts-expect-error - Allow to throw an error if the context is used without a provider
export const CheckoutContext = createContext<CheckoutContextProps>(stub)

const client = createClient(getPublicServerURL(), undefined, {
  'Polar-Version': API_VERSION,
})

interface CheckoutProviderProps {
  clientSecret: string
  initialCheckout: schemas['CheckoutPublic']
}

export const CheckoutProvider = ({
  clientSecret,
  initialCheckout,
  children,
}: React.PropsWithChildren<CheckoutProviderProps>) => {
  const [checkout, setCheckout] = useState(initialCheckout)

  const update = useCallback(
    async (data: schemas['CheckoutUpdatePublic']) => {
      const result = await checkoutsClientUpdate(
        client,
        {
          client_secret: clientSecret,
        },
        data,
      )

      if (result.ok) {
        setCheckout(result.value)
      }

      return result
    },
    [clientSecret],
  )

  const confirm = useCallback(
    async (data: schemas['CheckoutConfirmStripe']) => {
      const result = await checkoutsClientConfirm(
        client,
        { client_secret: clientSecret },
        data,
      )

      if (result.ok) {
        setCheckout(result.value)
      }

      return result
    },
    [clientSecret],
  )

  const cancelPayment = useCallback(async () => {
    const result = await checkoutsClientCancelPayment(client, {
      client_secret: clientSecret,
    })

    if (result.ok) {
      setCheckout(result.value)
    }

    return result
  }, [clientSecret])

  return (
    <CheckoutContext.Provider
      value={{
        checkout,
        update,
        confirm,
        cancelPayment,
      }}
    >
      {children}
    </CheckoutContext.Provider>
  )
}

export const useCheckout = () => {
  return useContext(CheckoutContext)
}
