import { BenefitPropertiesPanel } from '@/components/Benefit/BenefitProperties'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'

export default async function Page(props: {
  params: Promise<{ organization: string; benefitId: string }>
}) {
  const params = await props.params
  const api = await getServerSideAPI()
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  const { data: benefit } = await api.GET('/v1/benefits/{id}', {
    params: { path: { id: params.benefitId } },
  })
  if (!benefit || benefit.organization_id !== organization.id) {
    return null
  }
  return (
    <BenefitPropertiesPanel organization={organization} benefit={benefit} />
  )
}
