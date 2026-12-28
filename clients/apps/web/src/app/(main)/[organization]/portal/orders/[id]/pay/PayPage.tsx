'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { OrderPayment } from '@/components/CustomerPortal/OrderPayment/OrderPayment'
import { createClientSideAPI } from '@/utils/client'
import { schemas } from '@polar-sh/client'
import { useSearchParams } from 'next/navigation'
import { OrderPageShell } from '../OrderPageShell'

const PayPage = ({
  organization,
  order,
  customerSessionToken,
}: {
  organization: schemas['CustomerOrganization']
  order: schemas['CustomerOrder']
  customerSessionToken: string
}) => {
  const searchParams = useSearchParams()
  const api = createClientSideAPI(customerSessionToken)
  const backHref = `${getCustomerPortalPath(organization.slug)}/overview?${searchParams.toString()}`
  return (
    <OrderPageShell organization={organization} backHref={backHref}>
      <OrderPayment api={api} order={order} doneHref={backHref} />
    </OrderPageShell>
  )
}

export default PayPage
