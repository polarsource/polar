'use client'

import { schemas } from '@polar-sh/client'
import { CustomerMeterProperties } from './CustomerMeterProperties'
import { useCustomerMeterState } from './useCustomerMeterState'

// The customer meter's details as a surface of their own beside its page, on
// wide screens. Narrower ones show them inside the page instead.
export const CustomerMeterPropertiesPanel = ({
  organization,
  customer,
  meter,
}: {
  organization: schemas['Organization']
  customer: schemas['Customer']
  meter: schemas['Meter']
}) => {
  const state = useCustomerMeterState(organization, customer, meter)
  return (
    <aside className="dark:bg-polar-900 dark:border-polar-800 hidden w-[296px] shrink-0 flex-col overflow-y-auto rounded-2xl border border-gray-200 bg-white shadow-xs 2xl:flex">
      <CustomerMeterProperties
        organization={organization}
        customer={customer}
        meter={meter}
        state={state}
      />
    </aside>
  )
}
