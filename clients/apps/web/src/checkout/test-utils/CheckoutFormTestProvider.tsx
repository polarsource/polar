import type { schemas } from '@polar-sh/client'
import { useForm } from 'react-hook-form'
import { vi } from 'vitest'
import {
  CheckoutFormContext,
  type CheckoutFormContextProps,
} from '../providers/CheckoutFormProvider'

export const CheckoutFormTestProvider = ({
  checkout,
  children,
  ...overrides
}: React.PropsWithChildren<
  Partial<CheckoutFormContextProps> & {
    checkout: schemas['CheckoutPublic']
  }
>) => {
  const form = useForm<schemas['CheckoutUpdatePublic']>()

  return (
    <CheckoutFormContext.Provider
      value={{
        checkout,
        locale: 'en',
        form,
        update: vi.fn(async () => checkout),
        confirm: vi.fn(),
        loading: false,
        loadingLabel: undefined,
        isUpdatePending: false,
        trialUnavailable: false,
        ...overrides,
      }}
    >
      {children}
    </CheckoutFormContext.Provider>
  )
}
