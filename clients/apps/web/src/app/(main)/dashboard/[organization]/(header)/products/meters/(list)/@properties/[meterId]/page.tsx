import { MeterPropertiesPanel } from '@/components/Meter/MeterPropertiesPanel'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'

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
    return null
  }
  return <MeterPropertiesPanel organization={organization} meter={meter} />
}
