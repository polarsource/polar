import { CustomerMeterPropertiesPanel } from '@/components/Customer/CustomerMeter/CustomerMeterPropertiesPanel'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'

// Beside a customer's page under a meter: that customer's standing on it.
export default async function Page(props: {
  params: Promise<{ organization: string; meterId: string; customerId: string }>
}) {
  const params = await props.params
  const api = await getServerSideAPI()
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  const [{ data: customer }, { data: meter }] = await Promise.all([
    api.GET('/v1/customers/{id}', {
      params: { path: { id: params.customerId } },
    }),
    api.GET('/v1/meters/{id}', { params: { path: { id: params.meterId } } }),
  ])
  if (
    !customer ||
    !meter ||
    customer.organization_id !== organization.id ||
    meter.organization_id !== organization.id
  ) {
    return null
  }
  return (
    <CustomerMeterPropertiesPanel
      organization={organization}
      customer={customer}
      meter={meter}
    />
  )
}
