import { MeterSubpage } from '@/components/Meter/MeterSubpage'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { Metadata } from 'next'
import { notFound } from 'next/navigation'

export async function generateMetadata(): Promise<Metadata> {
  return { title: 'Customers' } // " | Polar is added by the template"
}

export default async function Page(props: {
  params: Promise<{ organization: string; meterId: string }>
}) {
  const params = await props.params
  const api = await getServerSideAPI()
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  const { data: meter } = await api.GET('/v1/meters/{id}', {
    params: { path: { id: params.meterId } },
  })
  if (!meter || meter.organization_id !== organization.id) {
    notFound()
  }
  return (
    <MeterSubpage
      organization={organization}
      meter={meter}
      section="customers"
    />
  )
}
