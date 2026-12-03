import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { VersionPropertiesPanel } from '../../[id]/VersionPropertiesPanel'

export default async function Page(props: {
  params: Promise<{ organization: string; id: string }>
}) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  return (
    <VersionPropertiesPanel organization={organization} catalogId={params.id} />
  )
}
