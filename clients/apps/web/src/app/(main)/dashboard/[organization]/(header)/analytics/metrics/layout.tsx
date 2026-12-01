import { MetricsPageBody } from '@/components/Metrics/dashboards/MetricsHeader'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { unwrap } from '@polar-sh/client'

export default async function Layout(props: {
  params: Promise<{ organization: string }>
  children: React.ReactNode
}) {
  const params = await props.params
  const api = await getServerSideAPI()
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )

  const limits = await unwrap(api.GET('/v1/metrics/limits'))

  return (
    <MetricsPageBody
      organization={organization}
      earliestDateISOString={limits.min_date}
    >
      {props.children}
    </MetricsPageBody>
  )
}
