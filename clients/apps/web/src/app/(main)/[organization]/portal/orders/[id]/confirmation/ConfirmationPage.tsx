'use client'

import { OrderPaymentConfirmation } from '@/components/CustomerPortal/OrderPayment/OrderPaymentConfirmation'
import { createClientSideAPI } from '@/utils/client'
import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { schemas } from '@polar-sh/client'
import { OrderPageShell } from '../OrderPageShell'

const ConfirmationPage = ({
  organization,
  order,
  customerSessionToken,
  clientSecret,
  portalQuery,
}: {
  organization: schemas['CustomerOrganization']
  order: schemas['CustomerOrder']
  customerSessionToken: string
  clientSecret: string
  portalQuery: string
}) => {
  const api = createClientSideAPI(customerSessionToken)
  const portalPath = getCustomerPortalPath(organization.slug)
  const backHref = `${portalPath}/overview?${portalQuery}`
  return (
    <OrderPageShell organization={organization} backHref={backHref}>
      <OrderPaymentConfirmation
        api={api}
        order={order}
        clientSecret={clientSecret}
        doneHref={backHref}
        retryHref={`${portalPath}/orders/${order.id}/pay?${portalQuery}`}
      />
    </OrderPageShell>
  )
}

export default ConfirmationPage
