import { redirect } from 'next/navigation'

// A customer's usage of a meter now lives under the meter.
export default async function Page(props: {
  params: Promise<{ organization: string; customerId: string; meterId: string }>
}) {
  const { organization, customerId, meterId } = await props.params
  redirect(
    `/dashboard/${organization}/products/meters/${meterId}/customers/${customerId}`,
  )
}
