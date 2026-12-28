import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { Metadata } from 'next'
import { RemovedPage } from './RemovedPage'

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: 'Removed', // " | Polar is added by the template"
  }
}

export default async function Page(props: {
  params: Promise<{ organization: string }>
}) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )

  return <RemovedPage organization={organization} />
}
