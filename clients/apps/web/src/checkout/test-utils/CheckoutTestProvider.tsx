import type { schemas } from '@polar-sh/client'
import { useForm } from 'react-hook-form'
import { vi } from 'vitest'
import {
  CheckoutContext,
  type CheckoutContextProps,
} from '../providers/CheckoutProvider'

export const CheckoutTestProvider = ({
  checkout,
  children,
  ...overrides
}: React.PropsWithChildren<
  Partial<CheckoutContextProps> & {
    checkout: schemas['CheckoutPublic']
  }
>) => {
  const form = useForm<schemas['CheckoutUpdatePublic']>()

  return (
    <CheckoutContext.Provider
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
    </CheckoutContext.Provider>
  )
}
